import * as THREE from "three";
import type { EditableModelComponent } from "@/lib/types";
import { resolveEffectiveProfile } from "@/lib/universal-math";
import {
  buildFilletedSteelShape,
  mergeWithCreaseNormals,
  transformPart,
} from "@/lib/cad-math-utils";
import type { HardwareGeometryDetail } from "./hardware-geometry";

const STRUCTURAL_GEOMETRY_CACHE = new Map<string, THREE.BufferGeometry>();

function markShared(geom: THREE.BufferGeometry): THREE.BufferGeometry {
  geom.userData = { ...(geom.userData || {}), sharedHardware: true };
  return geom;
}

export function hashShellGrid(
  grid: [number, number, number][][] | null | undefined,
  posRef: [number, number, number] = [0, 0, 0],
  thicknessMm = 120,
): string {
  if (!grid || grid.length < 2 || !grid[0] || grid[0].length < 2) return "";
  let h = 2166136261 >>> 0;
  const mix = (n: number) => {
    const q = Math.round(n * 1000);
    h ^= q & 0xff;
    h = Math.imul(h, 16777619) >>> 0;
    h ^= (q >>> 8) & 0xff;
    h = Math.imul(h, 16777619) >>> 0;
    h ^= (q >>> 16) & 0xff;
    h = Math.imul(h, 16777619) >>> 0;
  };
  mix(thicknessMm);
  for (let r = 0; r < grid.length; r++) {
    const row = grid[r];
    for (let c = 0; c < row.length; c++) {
      const pt = row[c];
      mix(pt[0] - posRef[0]);
      mix(pt[1] - posRef[1]);
      mix(pt[2] - posRef[2]);
    }
  }
  return `sg:${grid.length}x${grid[0].length}:${Math.round(thicknessMm)}:${h.toString(16)}`;
}

export function buildShellGridGeometry(
  grid: [number, number, number][][],
  posRef: [number, number, number],
  thicknessM = 0.12,
): THREE.BufferGeometry {
  const rows = grid.length;
  const cols = grid[0].length;
  const thk = Math.max(0.015, thicknessM);
  const local: THREE.Vector3[][] = Array.from({ length: rows }, (_, r) =>
    Array.from({ length: cols }, (_, c) => {
      const p = grid[r][c];
      return new THREE.Vector3(p[0] - posRef[0], p[1] - posRef[1], p[2] - posRef[2]);
    }),
  );
  const normals: THREE.Vector3[][] = Array.from({ length: rows }, () =>
    Array.from({ length: cols }, () => new THREE.Vector3()),
  );
  const e1 = new THREE.Vector3();
  const e2 = new THREE.Vector3();
  const cr = new THREE.Vector3();
  const nSum = new THREE.Vector3();
  for (let r = 0; r < rows - 1; r++) {
    for (let c = 0; c < cols - 1; c++) {
      const p00 = local[r][c];
      const p01 = local[r][c + 1];
      const p10 = local[r + 1][c];
      const p11 = local[r + 1][c + 1];
      e1.subVectors(p01, p00);
      e2.subVectors(p11, p00);
      cr.crossVectors(e1, e2);
      if (cr.lengthSq() > 1e-14) {
        normals[r][c].add(cr);
        normals[r][c + 1].add(cr);
        normals[r + 1][c + 1].add(cr);
        nSum.add(cr);
      }
      e1.subVectors(p11, p00);
      e2.subVectors(p10, p00);
      cr.crossVectors(e1, e2);
      if (cr.lengthSq() > 1e-14) {
        normals[r][c].add(cr);
        normals[r + 1][c + 1].add(cr);
        normals[r + 1][c].add(cr);
        nSum.add(cr);
      }
    }
  }
  const fallbackN = nSum.lengthSq() > 1e-12 ? nSum.clone().normalize() : new THREE.Vector3(0, 0, 1);
  const halfT = 0.5 * thk;
  const top: THREE.Vector3[][] = Array.from({ length: rows }, (_, r) =>
    Array.from({ length: cols }, (_, c) => {
      const n = normals[r][c].lengthSq() > 1e-12 ? normals[r][c].normalize() : fallbackN;
      return local[r][c].clone().addScaledVector(n, halfT);
    }),
  );
  const bot: THREE.Vector3[][] = Array.from({ length: rows }, (_, r) =>
    Array.from({ length: cols }, (_, c) => {
      const n = normals[r][c].lengthSq() > 1e-12 ? normals[r][c] : fallbackN;
      return local[r][c].clone().addScaledVector(n, -halfT);
    }),
  );

  const positions: number[] = [];
  const pushTri = (a: THREE.Vector3, b: THREE.Vector3, c: THREE.Vector3) => {
    e1.subVectors(b, a);
    e2.subVectors(c, a);
    cr.crossVectors(e1, e2);
    if (cr.lengthSq() <= 1e-14) return;
    positions.push(a.x, a.y, a.z, b.x, b.y, b.z, c.x, c.y, c.z);
  };

  for (let r = 0; r < rows - 1; r++) {
    for (let c = 0; c < cols - 1; c++) {
      pushTri(top[r][c], top[r][c + 1], top[r + 1][c + 1]);
      pushTri(top[r][c], top[r + 1][c + 1], top[r + 1][c]);
      pushTri(bot[r][c], bot[r + 1][c + 1], bot[r][c + 1]);
      pushTri(bot[r][c], bot[r + 1][c], bot[r + 1][c + 1]);
    }
  }
  // Closed perimeter rim along all 4 boundaries (outward CCW)
  for (let c = 0; c < cols - 1; c++) {
    pushTri(top[0][c], bot[0][c], bot[0][c + 1]);
    pushTri(top[0][c], bot[0][c + 1], top[0][c + 1]);
    pushTri(top[rows - 1][c], top[rows - 1][c + 1], bot[rows - 1][c + 1]);
    pushTri(top[rows - 1][c], bot[rows - 1][c + 1], bot[rows - 1][c]);
  }
  for (let r = 0; r < rows - 1; r++) {
    pushTri(top[r][0], top[r + 1][0], bot[r + 1][0]);
    pushTri(top[r][0], bot[r + 1][0], bot[r][0]);
    pushTri(top[r][cols - 1], bot[r][cols - 1], bot[r + 1][cols - 1]);
    pushTri(top[r][cols - 1], bot[r + 1][cols - 1], top[r + 1][cols - 1]);
  }

  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  g.computeVertexNormals();
  return g;
}

export function structuralGeometrySignature(
  component: EditableModelComponent,
  detail: HardwareGeometryDetail = "detailed",
): string | null {
  const u = component.universal;
  if (!u || !u.geometry || !u.geometry.profile) return null;
  const g = u.geometry;
  const cid = u.identity?.catalog_id ?? "";
  const vid = u.identity?.variant ?? "";
  const prof = resolveEffectiveProfile(g.profile, cid, vid);
  const strProfiles = new Set([
    "i_section",
    "h_section",
    "c_channel",
    "l_angle",
    "t_section",
    "z_purlin",
    "shs_tube",
    "rhs_tube",
    "chs_tube",
    "tapered_peb",
    "plate_girder",
    "castellated_beam",
    "rcc_beam",
    "rcc_column",
    "rcc_slab",
    "waffle_slab",
    "hollow_core_slab",
    "clt_panel",
    "glulam_member",
    "dome_shell",
    "hypar_shell",
    "tensile_membrane",
    "cable_stay",
    "mero_node",
  ]);
  if (!strProfiles.has(prof)) return null;
  const gridSig = hashShellGrid(
    g.shell_grid,
    component.transform?.position ?? [0, 0, 0],
    g.thickness_mm ?? 120,
  );
  return `str:${detail}|${cid}|${prof}|${g.width_mm ?? ""}|${g.height_mm ?? ""}|${g.thickness_mm ?? ""}|${g.length_mm ?? ""}|${g.diameter_mm ?? ""}|${g.outer_diameter_mm ?? ""}|${g.flange_width_mm ?? ""}|${g.web_thickness_mm ?? ""}|${g.flange_thickness_mm ?? ""}|${g.root_radius_mm ?? ""}|${(g as Record<string, unknown>).toe_radius_mm ?? ""}|${(g as Record<string, unknown>).flange_taper_deg ?? ""}|${(g as Record<string, unknown>).rbs_cut_depth_mm ?? ""}|${(g as Record<string, unknown>).snipe_mm ?? ""}|${g.lip_mm ?? ""}|${g.start_depth_mm ?? ""}|${g.end_depth_mm ?? ""}|${g.wall_thickness_mm ?? ""}|${g.web_hole_dia_mm ?? ""}|${g.opening_pitch_mm ?? ""}|${gridSig}`;
}

function buildStructuralBufferGeometry(
  component: EditableModelComponent,
  detail: HardwareGeometryDetail,
): THREE.BufferGeometry {
  const g = component.universal!.geometry;
  const cid = component.universal?.identity?.catalog_id ?? "";
  const vid = component.universal?.identity?.variant ?? "";
  const prof = resolveEffectiveProfile(g.profile, cid, vid);
  const detailed = detail === "detailed";
  const wM = Math.max(0.04, (g.width_mm ?? 300) / 1000);
  const hM = Math.max(0.04, (g.height_mm ?? 400) / 1000);
  const tM = Math.max(0.005, (g.thickness_mm ?? 18) / 1000);
  const dM = Math.max(0.04, (g.diameter_mm ?? 200) / 1000);
  const odM = Math.max(0.04, (g.outer_diameter_mm ?? dM * 1000) / 1000);
  const lM = Math.max(0.1, (g.length_mm ?? 4500) / 1000);
  const bfM = Math.max(0.04, (g.flange_width_mm ?? g.leg_width_mm ?? wM * 1000) / 1000);
  const twM = Math.max(0.004, (g.web_thickness_mm ?? g.wall_thickness_mm ?? 8) / 1000);
  const tfM = Math.max(0.005, (g.flange_thickness_mm ?? 13) / 1000);
  const r1M = (g.root_radius_mm ?? 12) / 1000;
  const r2M = Number((g as Record<string, unknown>).toe_radius_mm ?? 0) / 1000;
  const taperDeg = Number((g as Record<string, unknown>).flange_taper_deg ?? 0);
  const rbsCutM = Number((g as Record<string, unknown>).rbs_cut_depth_mm ?? 0) / 1000;
  const snipeM = Number((g as Record<string, unknown>).snipe_mm ?? 0) / 1000;

  if (
    (prof === "hypar_shell" || prof === "dome_shell" || prof === "tensile_membrane" || prof === "rcc_slab" || prof === "clt_panel") &&
    g.shell_grid &&
    g.shell_grid.length >= 2 &&
    g.shell_grid[0].length >= 2
  ) {
    return buildShellGridGeometry(g.shell_grid, component.transform?.position ?? [0, 0, 0], Math.max(0.02, tM));
  }

  if (["i_section", "h_section", "plate_girder", "castellated_beam"].includes(prof)) {
    if (!detailed && prof !== "castellated_beam") {
      return buildFilletedSteelShape(prof === "h_section" ? "H" : "I", { dM: hM, bfM, twM, tfM, lengthM: lM, rootRadiusM: 0 });
    }
    if (prof === "castellated_beam") {
      return buildFilletedSteelShape("CASTELLATED", {
        dM: hM,
        bfM,
        twM,
        tfM,
        lengthM: lM,
        holeDiaM: g.web_hole_dia_mm ? g.web_hole_dia_mm / 1000 : undefined,
        openingPitchM: g.opening_pitch_mm ? g.opening_pitch_mm / 1000 : undefined,
      });
    }
    const base = buildFilletedSteelShape(prof === "h_section" ? "H" : "I", { dM: hM, bfM, twM, tfM, lengthM: lM, rootRadiusM: r1M, toeRadiusM: r2M, flangeTaperDeg: taperDeg, rbsDogbone: rbsCutM > 0, rbsCutDepthM: rbsCutM, snipeM });
    if (prof === "plate_girder" && detailed) {
      const parts: THREE.BufferGeometry[] = [base];
      const sp = Math.max(0.8, (g.stiffener_spacing_mm ?? 1500) / 1000);
      const nSt = Math.max(3, Math.min(14, Math.floor(lM / sp) + 1));
      for (let i = 0; i < nSt; i++) {
        const z = -lM * 0.48 + (i / Math.max(1, nSt - 1)) * lM * 0.96;
        parts.push(transformPart(new THREE.BoxGeometry(bfM * 0.94, Math.max(0.05, hM - 2 * tfM), 0.014), 0, 0, 0, 0, 0, z));
      }
      return mergeWithCreaseNormals(parts, 36);
    }
    return base;
  }

  if (prof === "tapered_peb") {
    const d0 = Math.max(0.12, (g.start_depth_mm ?? 300) / 1000);
    const d1 = Math.max(0.12, (g.end_depth_mm ?? 650) / 1000);
    const slopeAng = Math.atan2(0.5 * (d1 - d0), lM);
    const flLen = Math.hypot(lM, 0.5 * (d1 - d0));
    const webShp = new THREE.Shape();
    webShp.moveTo(-lM * 0.5, -d0 * 0.5);
    webShp.lineTo(lM * 0.5, -d1 * 0.5);
    webShp.lineTo(lM * 0.5, d1 * 0.5);
    webShp.lineTo(-lM * 0.5, d0 * 0.5);
    webShp.closePath();
    const webG = transformPart(new THREE.ExtrudeGeometry(webShp, { depth: twM, bevelEnabled: false }), 0, Math.PI * 0.5, 0, 0, 0, 0);
    transformPart(webG, 0, 0, 0, twM * 0.5, 0, 0);
    const flTop = transformPart(new THREE.BoxGeometry(bfM, tfM, flLen), -slopeAng, 0, 0, 0, 0.25 * (d0 + d1), 0);
    const flBot = transformPart(new THREE.BoxGeometry(bfM, tfM, flLen), slopeAng, 0, 0, 0, -0.25 * (d0 + d1), 0);
    return mergeWithCreaseNormals([webG, flTop, flBot], 36);
  }

  if (prof === "c_channel") return buildFilletedSteelShape("C", { dM: hM, bfM, twM, tfM, lengthM: lM, rootRadiusM: r1M, toeRadiusM: r2M, flangeTaperDeg: taperDeg, snipeM });
  if (prof === "l_angle") return buildFilletedSteelShape("L", { dM: hM, bfM, twM, lengthM: lM, rootRadiusM: r1M, snipeM });
  if (prof === "t_section") return buildFilletedSteelShape("T", { dM: hM, bfM, twM, tfM, lengthM: lM, rootRadiusM: r1M, snipeM });
  if (prof === "z_purlin") return buildFilletedSteelShape("Z", { dM: hM, bfM, twM, lipM: (g.lip_mm ?? 20) / 1000, lengthM: lM });
  if (prof === "rhs_tube" || prof === "shs_tube") return buildFilletedSteelShape("RHS", { dM: hM, bfM: wM, twM, lengthM: lM });

  if (prof === "chs_tube") {
    const rOut = Math.max(0.025, odM * 0.5);
    const wt = Math.max(0.003, Math.min(rOut * 0.4, twM));
    const shp = new THREE.Shape();
    shp.absarc(0, 0, rOut, 0, Math.PI * 2, false);
    const hole = new THREE.Path();
    hole.absarc(0, 0, Math.max(0.004, rOut - wt), 0, Math.PI * 2, true);
    shp.holes.push(hole);
    return transformPart(new THREE.ExtrudeGeometry(shp, { depth: lM, bevelEnabled: false, curveSegments: detailed ? 20 : 10 }), 0, 0, 0, 0, 0, -lM * 0.5);
  }

  if (prof === "mero_node") {
    const rN = Math.max(0.04, odM * 0.5);
    const parts: THREE.BufferGeometry[] = [new THREE.SphereGeometry(rN, detailed ? 20 : 10, detailed ? 14 : 8)];
    for (const [ax, ay, az] of [[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0.7, 0, 0.7], [-0.7, 0, 0.7]]) {
      const dir = new THREE.Vector3(ax, ay, az).normalize();
      const stub = new THREE.CylinderGeometry(rN * 0.34, rN * 0.42, rN * 1.4, 8);
      stub.applyQuaternion(new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir));
      stub.translate(dir.x * rN * 0.9, dir.y * rN * 0.9, dir.z * rN * 0.9);
      parts.push(stub);
    }
    return mergeWithCreaseNormals(parts, 40);
  }

  if (prof === "hollow_core_slab") {
    const thk = Math.max(0.12, tM);
    const shp = new THREE.Shape();
    shp.moveTo(-wM * 0.5, -thk * 0.5);
    shp.lineTo(wM * 0.5, -thk * 0.5);
    shp.lineTo(wM * 0.5, thk * 0.5);
    shp.lineTo(-wM * 0.5, thk * 0.5);
    shp.closePath();
    const nV = Math.max(2, Math.min(8, Math.floor(wM / Math.max(0.18, thk * 0.85))));
    const vr = Math.min(thk * 0.34, wM / (nV * 3));
    for (let i = 0; i < nV; i++) {
      const cx = -wM * 0.5 + ((i + 0.5) / nV) * wM;
      const vp = new THREE.Path();
      vp.absarc(cx, 0, vr, 0, Math.PI * 2, true);
      shp.holes.push(vp);
    }
    const slab = transformPart(new THREE.ExtrudeGeometry(shp, { depth: lM, bevelEnabled: false, curveSegments: detailed ? 12 : 6 }), 0, 0, 0, 0, 0, -lM * 0.5);
    return transformPart(slab, Math.PI * 0.5, 0, 0);
  }

  if (prof === "waffle_slab") {
    const thk = Math.max(0.2, tM);
    const topT = Math.min(0.1, thk * 0.4);
    const ribH = thk - topT;
    const parts: THREE.BufferGeometry[] = [
      transformPart(new THREE.BoxGeometry(wM, lM, topT), 0, 0, 0, 0, 0, thk * 0.5 - topT * 0.5),
    ];
    for (let rx = -0.35; rx <= 0.36; rx += 0.35) {
      parts.push(transformPart(new THREE.BoxGeometry(0.14, lM, ribH), 0, 0, 0, rx * wM, 0, -topT * 0.5));
    }
    for (let ry = -0.35; ry <= 0.36; ry += 0.35) {
      parts.push(transformPart(new THREE.BoxGeometry(wM, 0.14, ribH), 0, 0, 0, 0, ry * lM, -topT * 0.5));
    }
    return mergeWithCreaseNormals(parts, 36);
  }

  if (prof === "dome_shell") {
    const rD = Math.max(1, wM * 0.5);
    const pts: THREE.Vector2[] = [new THREE.Vector2(0, 0)];
    for (let k = 0; k <= 10; k++) {
      const a = (k / 10) * Math.PI * 0.46;
      pts.push(new THREE.Vector2(rD * Math.cos(a), hM * Math.sin(a)));
    }
    for (let k = 10; k >= 0; k--) {
      const a = (k / 10) * Math.PI * 0.46;
      pts.push(new THREE.Vector2(rD * Math.cos(a) * 0.94, hM * Math.sin(a) * 0.9));
    }
    pts.push(new THREE.Vector2(0, 0));
    return transformPart(new THREE.LatheGeometry(pts, detailed ? 24 : 12), Math.PI * 0.5, 0, 0);
  }

  if (prof === "hypar_shell" || prof === "tensile_membrane") {
    const n = detailed ? 8 : 4;
    const autoGrid: [number, number, number][][] = [];
    for (let r = 0; r <= n; r++) {
      const row: [number, number, number][] = [];
      for (let c = 0; c <= n; c++) {
        const x = (c / n - 0.5) * wM;
        const y = (r / n - 0.5) * lM;
        const z = ((2 * x) / wM) * ((2 * y) / lM) * hM * 0.4;
        row.push([x, y, z]);
      }
      autoGrid.push(row);
    }
    return buildShellGridGeometry(autoGrid, [0, 0, 0]);
  }

  if (prof === "cable_stay") {
    const rC = Math.max(0.025, dM * 0.5);
    const parts: THREE.BufferGeometry[] = [
      transformPart(new THREE.CylinderGeometry(rC, rC, lM, detailed ? 14 : 8), Math.PI * 0.5, 0, 0),
    ];
    for (const sgn of [-1, 1]) {
      parts.push(transformPart(new THREE.CylinderGeometry(rC * 1.65, rC * 1.15, 0.28, 12), Math.PI * 0.5, 0, 0, 0, 0, sgn * (lM * 0.5 - 0.14)));
    }
    return mergeWithCreaseNormals(parts, 36);
  }

  if (prof === "rcc_column" && dM > 0 && wM === hM && cid.includes("CIRC")) {
    return transformPart(new THREE.CylinderGeometry(wM * 0.5, wM * 0.5, lM, detailed ? 20 : 10), Math.PI * 0.5, 0, 0);
  }

  // rcc_beam, rcc_column, rcc_slab, clt_panel, glulam_member with architectural chamfered edges
  if (detailed) {
    const ch = Math.min(0.02, Math.min(wM, hM) * 0.04);
    const shp = new THREE.Shape();
    shp.moveTo(-wM * 0.5 + ch, -hM * 0.5);
    shp.lineTo(wM * 0.5 - ch, -hM * 0.5);
    shp.lineTo(wM * 0.5, -hM * 0.5 + ch);
    shp.lineTo(wM * 0.5, hM * 0.5 - ch);
    shp.lineTo(wM * 0.5 - ch, hM * 0.5);
    shp.lineTo(-wM * 0.5 + ch, hM * 0.5);
    shp.lineTo(-wM * 0.5, hM * 0.5 - ch);
    shp.lineTo(-wM * 0.5, -hM * 0.5 + ch);
    shp.closePath();
    const depth = prof === "rcc_slab" || prof === "clt_panel" ? tM : lM;
    return transformPart(new THREE.ExtrudeGeometry(shp, { depth, bevelEnabled: false }), 0, 0, 0, 0, 0, -depth * 0.5);
  }
  return new THREE.BoxGeometry(wM, hM, prof === "rcc_slab" || prof === "clt_panel" ? tM : lM);
}

export function getSharedStructuralGeometry(
  component: EditableModelComponent,
  detail: HardwareGeometryDetail = "detailed",
): THREE.BufferGeometry | null {
  const sig = structuralGeometrySignature(component, detail);
  if (!sig) return null;
  const existing = STRUCTURAL_GEOMETRY_CACHE.get(sig);
  if (existing) return existing;
  const geom = markShared(buildStructuralBufferGeometry(component, detail));
  STRUCTURAL_GEOMETRY_CACHE.set(sig, geom);
  return geom;
}

export function clearStructuralGeometryCache(): void {
  for (const geom of STRUCTURAL_GEOMETRY_CACHE.values()) {
    geom.dispose();
  }
  STRUCTURAL_GEOMETRY_CACHE.clear();
}

export function getStructuralGeometryCacheStats(): { cachedGeometries: number; keys: string[] } {
  return {
    cachedGeometries: STRUCTURAL_GEOMETRY_CACHE.size,
    keys: Array.from(STRUCTURAL_GEOMETRY_CACHE.keys()),
  };
}
