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
      "escalator_truss",
      "site_security_fixture",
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
    vid,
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

function computeShellGridNormals(
  grid: [number, number, number][][],
  posRef: [number, number, number],
): { local: THREE.Vector3[][]; normals: THREE.Vector3[][] } {
  const rows = grid.length;
  const cols = grid[0].length;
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
  const fallback = nSum.lengthSq() > 1e-12 ? nSum.clone().normalize() : new THREE.Vector3(0, 0, 1);
  const flip = fallback.z < -0.15 ? -1 : 1;
  if (flip < 0) fallback.negate();
  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      if (flip < 0) normals[r][c].negate();
      if (normals[r][c].lengthSq() > 1e-12) {
        normals[r][c].normalize();
      } else {
        normals[r][c].copy(fallback);
      }
    }
  }
  return { local, normals };
}

function buildOrientedSegmentBar(
  pa: THREE.Vector3,
  pb: THREE.Vector3,
  na: THREE.Vector3,
  nb: THREE.Vector3,
  widthM: number,
  depthM: number,
  offsetM: number,
  tiltDeg = 0,
): THREE.BufferGeometry | null {
  const qa = pa.clone().addScaledVector(na, offsetM);
  const qb = pb.clone().addScaledVector(nb, offsetM);
  const seg = qb.clone().sub(qa);
  const len = seg.length();
  if (len < 0.035) return null;
  const geom = new THREE.BoxGeometry(widthM, len, depthM);
  if (Math.abs(tiltDeg) > 0.1) {
    geom.rotateY((tiltDeg * Math.PI) / 180);
  }
  const dir = seg.clone().divideScalar(len);
  const nAvg = na.clone().add(nb);
  if (nAvg.lengthSq() < 1e-10) nAvg.set(0, 0, 1);
  else nAvg.normalize();
  // Orthonormal basis: Y along segment, Z along outward normal, X = Y x Z
  let xAxis = new THREE.Vector3().crossVectors(dir, nAvg);
  if (xAxis.lengthSq() < 1e-8) {
    xAxis = new THREE.Vector3().crossVectors(dir, new THREE.Vector3(1, 0, 0));
    if (xAxis.lengthSq() < 1e-8) xAxis = new THREE.Vector3().crossVectors(dir, new THREE.Vector3(0, 1, 0));
  }
  xAxis.normalize();
  const zAxis = new THREE.Vector3().crossVectors(xAxis, dir).normalize();
  const mid = qa.add(qb).multiplyScalar(0.5);
  const mat4 = new THREE.Matrix4().makeBasis(xAxis, dir, zAxis);
  mat4.setPosition(mid);
  geom.applyMatrix4(mat4);
  return geom;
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
    (p === "curtain_wall" || p === "cladding_panel" || p === "roof_assembly" || p === "louver_screen") &&
    g.shell_grid &&
    g.shell_grid.length >= 2 &&
    g.shell_grid[0].length >= 2
  ) {
    const posRef: [number, number, number] = component.transform?.position ?? [0, 0, 0];
    const baseShell = buildShellGridGeometry(g.shell_grid, posRef, Math.max(0.02, tM));
    if (!detailed) return baseShell;

    const { local, normals } = computeShellGridNormals(g.shell_grid, posRef);
    const rows = local.length;
    const cols = local[0].length;
    const parts: THREE.BufferGeometry[] = [baseShell];
    const isLouver = p === "louver_screen" || cid === "arch_cladding_louvers" || vid.toUpperCase().includes("LOUVER");
    const isSeamRoof = p === "roof_assembly" || cid === "arch_roofing_waterproof" || vid.toUpperCase().includes("SEAM");

    if (p === "curtain_wall" || cid === "arch_curtain_wall") {
      const mW = 0.055;
      const mD = Math.max(0.09, tM + 0.045);
      for (let c = 0; c < cols; c++) {
        for (let r = 0; r < rows - 1; r++) {
          const bar = buildOrientedSegmentBar(local[r][c], local[r + 1][c], normals[r][c], normals[r + 1][c], mW, mD, 0.012);
          if (bar) parts.push(bar);
        }
      }
      for (let r = 0; r < rows; r++) {
        for (let c = 0; c < cols - 1; c++) {
          const bar = buildOrientedSegmentBar(local[r][c], local[r][c + 1], normals[r][c], normals[r][c + 1], 0.048, mD * 0.88, 0.01);
          if (bar) parts.push(bar);
        }
      }
    } else if (isLouver) {
      const nBlades = 4;
      const off = tM * 0.5 + 0.032;
      for (let b = 1; b <= nBlades; b++) {
        const rPos = (b / (nBlades + 1)) * (rows - 1);
        const r0 = Math.min(rows - 2, Math.floor(rPos));
        const alpha = rPos - r0;
        for (let c = 0; c < cols - 1; c++) {
          const pa = local[r0][c].clone().lerp(local[r0 + 1][c], alpha);
          const pb = local[r0][c + 1].clone().lerp(local[r0 + 1][c + 1], alpha);
          const na = normals[r0][c].clone().lerp(normals[r0 + 1][c], alpha).normalize();
          const nb = normals[r0][c + 1].clone().lerp(normals[r0 + 1][c + 1], alpha).normalize();
          const blade = buildOrientedSegmentBar(pa, pb, na, nb, 0.022, 0.14, off, 35);
          if (blade) parts.push(blade);
        }
      }
    } else if (isSeamRoof) {
      const nSeams = Math.max(cols, Math.min(7, cols * 2 - 1));
      const off = tM * 0.5 + 0.028;
      for (let s = 0; s < nSeams; s++) {
        const cPos = (s / Math.max(1, nSeams - 1)) * (cols - 1);
        const c0 = Math.min(cols - 2, Math.floor(cPos));
        const beta = cPos - c0;
        for (let r = 0; r < rows - 1; r++) {
          const pa = local[r][c0].clone().lerp(local[r][c0 + 1], beta);
          const pb = local[r + 1][c0].clone().lerp(local[r + 1][c0 + 1], beta);
          const na = normals[r][c0].clone().lerp(normals[r][c0 + 1], beta).normalize();
          const nb = normals[r + 1][c0].clone().lerp(normals[r + 1][c0 + 1], beta).normalize();
          const rib = buildOrientedSegmentBar(pa, pb, na, nb, 0.042, 0.062, off);
          if (rib) parts.push(rib);
        }
      }
    }

    return parts.length > 1 ? mergeWithCreaseNormals(parts, 36) : baseShell;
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

  if (p === "elevator_system" || p === "escalator_system" || p === "escalator_truss") {
    if (p === "escalator_truss") {
      const span = lM;
      const parts: THREE.BufferGeometry[] = [
        transformPart(new THREE.BoxGeometry(span * 0.18, wM, Math.max(0.16, hM * 0.14)), 0, 0, 0, -0.41 * span, 0, -0.42 * hM),
        transformPart(new THREE.BoxGeometry(span * 0.18, wM, Math.max(0.16, hM * 0.14)), 0, 0, 0, 0.41 * span, 0, 0.42 * hM),
      ];
      const diagLen = Math.hypot(0.88 * span, 0.80 * hM);
      const tilt = Math.atan2(0.80 * hM, 0.88 * span);
      for (const sy of [-0.46 * wM, 0.46 * wM]) {
        parts.push(transformPart(new THREE.BoxGeometry(diagLen, Math.max(0.07, wM * 0.05), Math.max(0.08, hM * 0.04)), 0, -tilt, 0, 0, sy, 0));
        parts.push(transformPart(new THREE.BoxGeometry(diagLen, Math.max(0.05, wM * 0.03), Math.max(0.06, hM * 0.03)), 0, -tilt, 0, 0, sy, 0.22 * hM));
      }
      if (detailed) {
        for (let i = 0; i < 7; i++) {
          const fx = (i + 0.5) / 7 - 0.5;
          parts.push(transformPart(new THREE.BoxGeometry(span * 0.09, wM * 0.72, Math.max(0.06, hM * 0.04)), 0, 0, 0, fx * 0.72 * span, 0, fx * 0.72 * hM));
        }
      }
      return mergeWithCreaseNormals(parts, 36);
    }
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
    if (p === "roof_assembly" && vid.toUpperCase().includes("GUTTER")) {
      const wall = Math.max(0.002, Math.min(0.01, Math.min(wM, tM) * 0.04));
      const hw = wM * 0.5;
      const ht = tM * 0.5;
      const shp = new THREE.Shape();
      shp.moveTo(-hw, -ht);
      shp.lineTo(hw, -ht);
      shp.lineTo(hw, ht);
      shp.lineTo(hw - wall, ht);
      shp.lineTo(hw - wall, -ht + wall);
      shp.lineTo(-hw + wall, -ht + wall);
      shp.lineTo(-hw + wall, ht);
      shp.lineTo(-hw, ht);
      shp.closePath();
      const extr = new THREE.ExtrudeGeometry(shp, { depth: lM, bevelEnabled: false });
      extr.translate(0, 0, -lM * 0.5);
      return transformPart(extr, Math.PI * 0.5, 0, 0);
    }
    const parts: THREE.BufferGeometry[] = [new THREE.BoxGeometry(wM, lM, tM)];
    if (detailed && (p === "roof_assembly" || p === "ceiling_grid")) {
      const pitch = p === "ceiling_grid" ? 0.6 : 0.3;
      const nRib = Math.max(3, Math.min(12, Math.floor(wM / pitch)));
      const ribH = tM * 0.45;
      for (let i = 0; i < nRib; i++) {
        const x = -wM * 0.45 + (i / Math.max(1, nRib - 1)) * wM * 0.9;
        parts.push(transformPart(new THREE.BoxGeometry(0.025, lM, ribH), 0, 0, 0, x, 0, 0.5 * tM + 0.5 * ribH));
      }
    }
    return mergeWithCreaseNormals(parts, 36);
  }

  if (p === "site_security_fixture") {
    const vU = vid.toUpperCase();
    if (vU.includes("BOLLARD")) {
      const baseT = Math.max(0.024, hM * 0.04);
      return mergeWithCreaseNormals([
        transformPart(new THREE.BoxGeometry(Math.max(0.12, wM * 1.15), Math.max(0.12, tM * 1.15), baseT), 0, 0, 0, 0, 0, -0.5 * hM + baseT * 0.5),
        transformPart(new THREE.CylinderGeometry(Math.max(0.04, Math.min(wM, tM) * 0.42), Math.max(0.04, Math.min(wM, tM) * 0.42), Math.max(0.10, hM - baseT), 12), Math.PI * 0.5, 0, 0, 0, 0, baseT * 0.5),
      ], 36);
    }
    if (vU.includes("BARRIER")) {
      const cabW = Math.max(0.24, Math.min(0.48, lM * 0.10));
      return mergeWithCreaseNormals([
        transformPart(new THREE.BoxGeometry(cabW, tM, hM), 0, 0, 0, -0.5 * lM + cabW * 0.5, 0, 0),
        transformPart(new THREE.BoxGeometry(Math.max(0.4, lM - cabW * 1.2), Math.max(0.04, tM * 0.22), Math.max(0.045, hM * 0.09)), 0, 0, 0, 0.06 * lM, 0, 0.34 * hM),
      ], 36);
    }
    if (vU.includes("MANHOLE") || vU.includes("CATCH")) {
      const rO = Math.max(0.12, Math.min(wM, tM) * 0.48);
      return mergeWithCreaseNormals([
        transformPart(new THREE.CylinderGeometry(rO, rO, hM * 0.90, 14), Math.PI * 0.5, 0, 0, 0, 0, -0.05 * hM),
        transformPart(new THREE.CylinderGeometry(rO * 0.88, rO * 0.88, Math.max(0.025, hM * 0.08), 14), Math.PI * 0.5, 0, 0, 0, 0, 0.46 * hM),
      ], 36);
    }
    return mergeWithCreaseNormals([
      new THREE.BoxGeometry(lM * 0.85, Math.max(0.02, tM * 0.72), Math.max(0.024, hM * 0.75)),
      transformPart(new THREE.BoxGeometry(Math.max(0.03, lM * 0.18), Math.max(0.016, tM * 0.45), Math.max(0.02, hM * 0.35)), 0, 0, 0, 0.36 * lM, 0.35 * tM, 0.32 * hM),
    ], 36);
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
