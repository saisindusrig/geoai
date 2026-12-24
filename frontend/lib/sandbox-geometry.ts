import * as THREE from "three";
import { acceleratedRaycast, computeBoundsTree, disposeBoundsTree, MeshBVH } from "three-mesh-bvh";
import type { EditableModelComponent, EditableModelDocument } from "@/lib/types";
import { expandOccurrencePatterns } from "@/lib/editable-model";
import { componentRotationOrder } from "./editor-transform";
export { componentRotationOrder, expandOccurrencePatterns };
import { nativeGeometry } from "./native-catalog";
import { cadBufferGeometry } from "@/lib/cad-mesh";
import { getSharedHardwareGeometry, type HardwareGeometryDetail } from "@/lib/hardware-geometry";
import { getSharedDetailingGeometry } from "@/lib/detailing-geometry";
import { getSharedGeotechGeometry } from "@/lib/geotech-geometry";
import { getSharedStructuralGeometry } from "@/lib/structural-geometry";
import { getSharedArchGeometry } from "@/lib/arch-geometry";
import { getSharedMepGeometry } from "@/lib/mep-geometry";
import { getSharedTransportGeometry } from "@/lib/transport-geometry";
import { catalogPartGeometry } from "@/lib/catalog-part-geometry";
import { getSharedSpecialInfraGeometry } from "@/lib/special-infra-geometry";
import { getSharedTempWorksGeometry } from "@/lib/temp-works-geometry";
import { buildChamferedHexGeometry } from "@/lib/cad-math-utils";
import { buildShellGridGeometry, hashShellGrid } from "@/lib/structural-geometry";
import type { FreeformBooleanShapeSpec, FreeformOpLiteral, FreeformRecipeSpec } from "@/lib/universal-component";

type BatchedSegment = {
  kind?: string;
  start?: [number, number, number];
  end?: [number, number, number];
  radius_m?: number;
  center?: [number, number, number];
  size?: [number, number, number];
  rotation_deg?: [number, number, number];
  rotation_z_deg?: number;
  across_flats_m?: number;
  height_m?: number;
  bore_radius_m?: number;
  outer_radius_m?: number;
  inner_radius_m?: number;
  thickness_m?: number;
  normal?: [number, number, number];
};

function mergeNonIndexedGeometries(parts: THREE.BufferGeometry[]): THREE.BufferGeometry {
  const nonIndexed = parts.map((g) => (g.index ? g.toNonIndexed() : g));
  let totalVertices = 0;
  for (const g of nonIndexed) {
    totalVertices += g.getAttribute("position").count;
  }
  const positions = new Float32Array(totalVertices * 3);
  const normals = new Float32Array(totalVertices * 3);
  let offset = 0;
  for (let i = 0; i < nonIndexed.length; i += 1) {
    const g = nonIndexed[i];
    if (!g.getAttribute("normal")) g.computeVertexNormals();
    const posAttr = g.getAttribute("position");
    const normAttr = g.getAttribute("normal");
    for (let v = 0; v < posAttr.count; v += 1) {
      const idx = (offset + v) * 3;
      positions[idx] = posAttr.getX(v);
      positions[idx + 1] = posAttr.getY(v);
      positions[idx + 2] = posAttr.getZ(v);
      normals[idx] = normAttr.getX(v);
      normals[idx + 1] = normAttr.getY(v);
      normals[idx + 2] = normAttr.getZ(v);
    }
    offset += posAttr.count;
    if (g !== parts[i]) g.dispose();
    parts[i].dispose();
  }
  const merged = new THREE.BufferGeometry();
  merged.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  merged.setAttribute("normal", new THREE.Float32BufferAttribute(normals, 3));
  return merged;
}

export function buildBatchedSegmentsGeometry(
  segments: BatchedSegment[],
  centerOrigin: [number, number, number],
  rotationDeg: [number, number, number],
  radialSegments = 14,
  eulerOrder: THREE.EulerOrder = "ZYX",
): THREE.BufferGeometry | null {
  const parts: THREE.BufferGeometry[] = [];
  const yUp = new THREE.Vector3(0, 1, 0);
  const zUp = new THREE.Vector3(0, 0, 1);
  const centerVec = new THREE.Vector3(...centerOrigin);
  const invQuat = new THREE.Quaternion()
    .setFromEuler(
      new THREE.Euler(
        ...(rotationDeg.map(THREE.MathUtils.degToRad) as [number, number, number]),
        eulerOrder,
      ),
    )
    .invert();

  const orientDir = (raw?: [number, number, number]) => {
    const dirWorld =
      Array.isArray(raw) && raw.length === 3
        ? new THREE.Vector3(Number(raw[0]) || 0, Number(raw[1]) || 0, Number(raw[2]) || 1)
        : new THREE.Vector3(0, 0, 1);
    if (dirWorld.lengthSq() < 1e-9) dirWorld.set(0, 0, 1);
    return dirWorld.normalize().applyQuaternion(invQuat).normalize();
  };

  for (const seg of segments) {
    const kind = String(seg.kind || "cylinder").toLowerCase();
    if ((kind === "hex_nut" || kind === "hex_head") && Array.isArray(seg.center) && seg.center.length === 3) {
      const af = Math.max(0.012, Number(seg.across_flats_m ?? 0.036));
      const hh = Math.max(0.008, Number(seg.height_m ?? 0.022));
      const bore = kind === "hex_nut" ? Math.max(0.004, Number(seg.bore_radius_m ?? af * 0.28)) : 0;
      const hex = buildChamferedHexGeometry(af, hh, bore, kind === "hex_nut");
      const localC = new THREE.Vector3(...seg.center).sub(centerVec).applyQuaternion(invQuat);
      const q = new THREE.Quaternion().setFromUnitVectors(zUp, orientDir(seg.normal));
      hex.applyMatrix4(new THREE.Matrix4().compose(localC, q, new THREE.Vector3(1, 1, 1)));
      parts.push(hex);
      continue;
    }
    if (kind === "washer" && Array.isArray(seg.center) && seg.center.length === 3) {
      const rOut = Math.max(0.01, Number(seg.outer_radius_m ?? 0.026));
      const rIn = Math.max(0.004, Math.min(rOut * 0.85, Number(seg.inner_radius_m ?? rOut * 0.52)));
      const thk = Math.max(0.003, Number(seg.thickness_m ?? 0.006));
      const shp = new THREE.Shape();
      shp.absarc(0, 0, rOut, 0, Math.PI * 2, false);
      const hole = new THREE.Path();
      hole.absarc(0, 0, rIn, 0, Math.PI * 2, true);
      shp.holes.push(hole);
      const ring = new THREE.ExtrudeGeometry(shp, { depth: thk, bevelEnabled: false, curveSegments: 16 });
      ring.translate(0, 0, -thk * 0.5);
      const localC = new THREE.Vector3(...seg.center).sub(centerVec).applyQuaternion(invQuat);
      const q = new THREE.Quaternion().setFromUnitVectors(zUp, orientDir(seg.normal));
      ring.applyMatrix4(new THREE.Matrix4().compose(localC, q, new THREE.Vector3(1, 1, 1)));
      parts.push(ring);
      continue;
    }
    if (kind === "box" && Array.isArray(seg.center) && Array.isArray(seg.size) && seg.center.length === 3 && seg.size.length === 3) {
      const bx = Math.max(0.004, Number(seg.size[0]) || 0.05);
      const by = Math.max(0.004, Number(seg.size[1]) || 0.05);
      const bz = Math.max(0.004, Number(seg.size[2]) || 0.05);
      const box = new THREE.BoxGeometry(bx, by, bz);
      const localC = new THREE.Vector3(...seg.center).sub(centerVec).applyQuaternion(invQuat);
      const worldEuler = Array.isArray(seg.rotation_deg) && seg.rotation_deg.length === 3
        ? new THREE.Euler(
            THREE.MathUtils.degToRad(Number(seg.rotation_deg[0]) || 0),
            THREE.MathUtils.degToRad(Number(seg.rotation_deg[1]) || 0),
            THREE.MathUtils.degToRad(Number(seg.rotation_deg[2]) || 0),
            "ZYX",
          )
        : new THREE.Euler(0, 0, THREE.MathUtils.degToRad(Number(seg.rotation_z_deg ?? 0)), "ZYX");
      const q = invQuat.clone().multiply(new THREE.Quaternion().setFromEuler(worldEuler));
      box.applyMatrix4(new THREE.Matrix4().compose(localC, q, new THREE.Vector3(1, 1, 1)));
      parts.push(box);
      continue;
    }
    if (!Array.isArray(seg.start) || !Array.isArray(seg.end)) continue;
    const start = new THREE.Vector3(...seg.start).sub(centerVec).applyQuaternion(invQuat);
    const end = new THREE.Vector3(...seg.end).sub(centerVec).applyQuaternion(invQuat);
    const dir = end.clone().sub(start);
    const len = dir.length();
    if (!Number.isFinite(len) || len < 1e-4) continue;
    const r = Math.max(0.004, Number(seg.radius_m ?? 0.025));
    const cyl = new THREE.CylinderGeometry(r, r, len, radialSegments, 1, false);
    const q = new THREE.Quaternion().setFromUnitVectors(yUp, dir.normalize());
    const m = new THREE.Matrix4().compose(start.add(end).multiplyScalar(0.5), q, new THREE.Vector3(1, 1, 1));
    cyl.applyMatrix4(m);
    parts.push(cyl);
  }
  if (!parts.length) return null;
  return mergeNonIndexedGeometries(parts);
}

export type InstanceTransformEntry =
  | number[]
  | {
      position?: [number, number, number];
      rotation_deg?: [number, number, number];
      scale?: [number, number, number];
      matrix?: number[];
    };

function resolveInstanceMatrix(entry: InstanceTransformEntry): THREE.Matrix4 | null {
  if (Array.isArray(entry) && entry.length === 16 && entry.every(Number.isFinite)) {
    return new THREE.Matrix4().fromArray(entry);
  }
  if (entry && typeof entry === "object" && !Array.isArray(entry)) {
    if (Array.isArray(entry.matrix) && entry.matrix.length === 16 && entry.matrix.every(Number.isFinite)) {
      return new THREE.Matrix4().fromArray(entry.matrix);
    }
    const pos = Array.isArray(entry.position) && entry.position.length === 3 ? entry.position : [0, 0, 0];
    const rot = Array.isArray(entry.rotation_deg) && entry.rotation_deg.length === 3 ? entry.rotation_deg : [0, 0, 0];
    const scl = Array.isArray(entry.scale) && entry.scale.length === 3 ? entry.scale : [1, 1, 1];
    const q = new THREE.Quaternion().setFromEuler(
      new THREE.Euler(
        THREE.MathUtils.degToRad(Number(rot[0]) || 0),
        THREE.MathUtils.degToRad(Number(rot[1]) || 0),
        THREE.MathUtils.degToRad(Number(rot[2]) || 0),
        "ZYX",
      ),
    );
    return new THREE.Matrix4().compose(
      new THREE.Vector3(Number(pos[0]) || 0, Number(pos[1]) || 0, Number(pos[2]) || 0),
      q,
      new THREE.Vector3(Number(scl[0]) || 1, Number(scl[1]) || 1, Number(scl[2]) || 1),
    );
  }
  return null;
}

export function extractInstanceTransforms(component: EditableModelComponent): THREE.Matrix4[] {
  const metaRaw = component.metadata?.instance_transforms ?? component.metadata?.instances;
  const geomRaw = (component.universal?.geometry as Record<string, unknown> | undefined)?.instance_transforms;
  const rawList = Array.isArray(metaRaw) ? metaRaw : Array.isArray(geomRaw) ? geomRaw : null;
  if (!rawList || rawList.length < 2) return [];
  const matrices: THREE.Matrix4[] = [];
  for (const item of rawList) {
    const m = resolveInstanceMatrix(item as InstanceTransformEntry);
    if (m) matrices.push(m);
  }
  return matrices.length >= 2 ? matrices : [];
}

export function isMicroHardwareOrInstanced(component: EditableModelComponent, instanceCount = 1): boolean {
  if (instanceCount >= 2) return true;
  const cid = component.universal?.identity?.catalog_id ?? "";
  if (cid.startsWith("hw.")) return true;
  return /bolt|fastener|nut|washer|anchor|rivet|screw|nail|stud|coupler|rebar/i.test(component.category || "");
}

function signedArea2D(pts: readonly [number, number][]): number {
  let a = 0;
  for (let i = 0; i < pts.length; i++) {
    const [x0, y0] = pts[i];
    const [x1, y1] = pts[(i + 1) % pts.length];
    a += x0 * y1 - x1 * y0;
  }
  return 0.5 * a;
}

function dedupeLoopPoints(pts: readonly number[][]): number[][] {
  if (pts.length >= 2) {
    const a = pts[0];
    const b = pts[pts.length - 1];
    const d = Math.hypot((a[0] ?? 0) - (b[0] ?? 0), (a[1] ?? 0) - (b[1] ?? 0), (a[2] ?? 0) - (b[2] ?? 0));
    if (d < 1e-8) return pts.slice(0, -1);
  }
  return [...pts];
}

function resampleClosedLoop(pts: readonly number[][], nOut: number): number[][] {
  const clean = dedupeLoopPoints(pts);
  if (clean.length === nOut || clean.length < 3) return clean;
  const dims = clean[0].length;
  const closed = [...clean, clean[0]];
  const cum: number[] = [0];
  for (let i = 0; i < closed.length - 1; i++) {
    const p0 = closed[i];
    const p1 = closed[i + 1];
    const segLen = Math.hypot(
      (p1[0] ?? 0) - (p0[0] ?? 0),
      (p1[1] ?? 0) - (p0[1] ?? 0),
      dims >= 3 ? (p1[2] ?? 0) - (p0[2] ?? 0) : 0,
    );
    cum.push(cum[cum.length - 1] + segLen);
  }
  const total = cum[cum.length - 1];
  if (total <= 1e-12) return clean.slice(0, nOut);
  const out: number[][] = [];
  for (let k = 0; k < nOut; k++) {
    const target = (k / nOut) * total;
    let seg = 0;
    while (seg < cum.length - 2 && cum[seg + 1] < target) seg++;
    const span = Math.max(1e-12, cum[seg + 1] - cum[seg]);
    const t = Math.max(0, Math.min(1, (target - cum[seg]) / span));
    const row: number[] = [];
    for (let d = 0; d < dims; d++) {
      row.push((closed[seg][d] ?? 0) * (1 - t) + (closed[seg + 1][d] ?? 0) * t);
    }
    out.push(row);
  }
  return out;
}

function earclip2D(ptsIn: readonly [number, number][]): [number, number, number][] {
  const n = ptsIn.length;
  if (n < 3) return [];
  const area = signedArea2D(ptsIn);
  const reversed = area < 0;
  const pts = reversed ? [...ptsIn].reverse() : [...ptsIn];
  const idxMap = reversed
    ? Array.from({ length: n }, (_, i) => n - 1 - i)
    : Array.from({ length: n }, (_, i) => i);
  const remaining = Array.from({ length: n }, (_, i) => i);
  const tris: [number, number, number][] = [];
  const cross = (a: [number, number], b: [number, number], c: [number, number]) =>
    (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
  const inTri = (p: [number, number], a: [number, number], b: [number, number], c: [number, number]) =>
    cross(a, b, p) >= -1e-9 && cross(b, c, p) >= -1e-9 && cross(c, a, p) >= -1e-9;

  let guard = n * n * 2;
  while (remaining.length > 3 && guard > 0) {
    guard--;
    let found = false;
    const m = remaining.length;
    for (let i = 0; i < m; i++) {
      const ip = remaining[(i - 1 + m) % m];
      const ic = remaining[i];
      const ix = remaining[(i + 1) % m];
      const pa = pts[ip];
      const pb = pts[ic];
      const pc = pts[ix];
      if (cross(pa, pb, pc) <= 1e-10) continue;
      let blocked = false;
      for (const j of remaining) {
        if (j !== ip && j !== ic && j !== ix && inTri(pts[j], pa, pb, pc)) {
          blocked = true;
          break;
        }
      }
      if (blocked) continue;
      tris.push([idxMap[ip], idxMap[ic], idxMap[ix]]);
      remaining.splice(i, 1);
      found = true;
      break;
    }
    if (!found) break;
  }
  if (remaining.length === 3) {
    tris.push([idxMap[remaining[0]], idxMap[remaining[1]], idxMap[remaining[2]]]);
  }
  return tris;
}

function skinRingsWatertight(
  rings3d: THREE.Vector3[][],
  capStart2d: [number, number][] | null,
  capEnd2d: [number, number][] | null,
  flipWinding = false,
): THREE.BufferGeometry {
  const nRings = rings3d.length;
  const nPts = rings3d[0]?.length ?? 0;
  const positions: number[] = [];
  const pushTri = (a: THREE.Vector3, b: THREE.Vector3, c: THREE.Vector3) => {
    if (flipWinding) {
      positions.push(a.x, a.y, a.z, c.x, c.y, c.z, b.x, b.y, b.z);
    } else {
      positions.push(a.x, a.y, a.z, b.x, b.y, b.z, c.x, c.y, c.z);
    }
  };
  for (let r = 0; r < nRings - 1; r++) {
    for (let j = 0; j < nPts; j++) {
      const jn = (j + 1) % nPts;
      const p00 = rings3d[r][j];
      const p01 = rings3d[r][jn];
      const p10 = rings3d[r + 1][j];
      const p11 = rings3d[r + 1][jn];
      pushTri(p00, p01, p11);
      pushTri(p00, p11, p10);
    }
  }
  if (capStart2d && capStart2d.length >= 3) {
    for (const [a, b, c] of earclip2D(capStart2d)) {
      pushTri(rings3d[0][a], rings3d[0][c], rings3d[0][b]);
    }
  }
  if (capEnd2d && capEnd2d.length >= 3) {
    const last = rings3d[nRings - 1];
    for (const [a, b, c] of earclip2D(capEnd2d)) {
      pushTri(last[a], last[b], last[c]);
    }
  }
  const geom = new THREE.BufferGeometry();
  geom.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  geom.computeVertexNormals();
  return geom;
}

export function resolveFreeformOperation(component: EditableModelComponent): FreeformOpLiteral | null {
  const u = component.universal;
  if (!u?.geometry) return null;
  const op = u.geometry.freeform_recipe?.operation;
  if (op) return op;
  const prof = (u.geometry.profile || "").trim().toLowerCase();
  if (
    prof === "freeform_loft" ||
    prof === "freeform_revolve" ||
    prof === "freeform_sweep" ||
    prof === "freeform_shell" ||
    prof === "freeform_boolean"
  ) {
    return prof;
  }
  const vid = (u.identity?.variant || "").trim().toUpperCase();
  if (vid.includes("FREEFORM-LOFT") || vid.endsWith("-LOFT")) return "freeform_loft";
  if (vid.includes("FREEFORM-REVOLVE") || vid.endsWith("-REVOLVE")) return "freeform_revolve";
  if (vid.includes("FREEFORM-SWEEP") || vid.endsWith("-SWEEP")) return "freeform_sweep";
  if (vid.includes("FREEFORM-SHELL")) return "freeform_shell";
  if (vid.includes("FREEFORM-BOOLEAN") || vid.endsWith("-BOOLEAN")) return "freeform_boolean";
  return null;
}

export function freeformGeometrySignature(
  component: EditableModelComponent,
  detail: HardwareGeometryDetail = "detailed",
): string | null {
  const op = resolveFreeformOperation(component);
  if (!op) return null;
  const g = component.universal!.geometry;
  const recipe = g.freeform_recipe;
  const gridSig = hashShellGrid(
    recipe?.shell_grid_m ?? g.shell_grid,
    recipe?.shell_grid_m ? [0, 0, 0] : component.transform?.position ?? [0, 0, 0],
    recipe?.shell_thickness_mm ?? g.thickness_mm ?? 120,
  );
  return JSON.stringify([
    "freeform",
    detail,
    op,
    g.width_mm ?? 0,
    g.height_mm ?? 0,
    g.length_mm ?? 0,
    g.thickness_mm ?? 0,
    recipe ?? null,
    gridSig,
  ]);
}

function pointInPolygon2D(px: number, py: number, poly: readonly [number, number][]): boolean {
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const xi = poly[i][0];
    const yi = poly[i][1];
    const xj = poly[j][0];
    const yj = poly[j][1];
    const intersect = yi > py !== yj > py && px < ((xj - xi) * (py - yi)) / (yj - yi + 1e-18) + xi;
    if (intersect) inside = !inside;
  }
  return inside;
}

function pointInShapeSpec(pt: [number, number, number], spec: FreeformBooleanShapeSpec): boolean {
  const c = spec.center_m ?? [0, 0, 0];
  const lx = pt[0] - c[0];
  const ly = pt[1] - c[1];
  const lz = pt[2] - c[2];
  if (spec.kind === "box") {
    const s = spec.size_m ?? [spec.width_m ?? 4, spec.depth_m ?? 4, spec.height_m ?? 4];
    return Math.abs(lx) <= 0.5 * s[0] && Math.abs(ly) <= 0.5 * s[1] && Math.abs(lz) <= 0.5 * s[2];
  }
  if (spec.kind === "cylinder") {
    const r = spec.radius_m ?? 2;
    const h = spec.height_m ?? 6;
    return lx * lx + ly * ly <= r * r && Math.abs(lz) <= 0.5 * h;
  }
  if (spec.kind === "twisted_tower") {
    const w = spec.width_m ?? 12;
    const d = spec.depth_m ?? 12;
    const h = spec.height_m ?? 30;
    if (lz < 0 || lz > h) return false;
    const t = Math.max(0, Math.min(1, lz / h));
    const twistRad = THREE.MathUtils.degToRad((spec.total_twist_deg ?? 60) * t);
    const taper = 1 + ((spec.taper_ratio ?? 1) - 1) * t;
    const ca = Math.cos(-twistRad);
    const sa = Math.sin(-twistRad);
    const ux = (lx * ca - ly * sa) / Math.max(1e-4, taper);
    const uy = (lx * sa + ly * ca) / Math.max(1e-4, taper);
    return Math.abs(ux) <= 0.5 * w && Math.abs(uy) <= 0.5 * d;
  }
  if (spec.kind === "mesh" && Array.isArray(spec.vertices_m) && Array.isArray(spec.faces)) {
    const verts = spec.vertices_m;
    const faces = spec.faces;
    let hits = 0;
    const rayDir = new THREE.Vector3(0.31, 0.57, 0.76).normalize();
    const orig = new THREE.Vector3(pt[0], pt[1], pt[2]);
    const ray = new THREE.Ray(orig, rayDir);
    const va = new THREE.Vector3();
    const vb = new THREE.Vector3();
    const vc = new THREE.Vector3();
    const target = new THREE.Vector3();
    for (const [i0, i1, i2] of faces) {
      const p0 = verts[i0];
      const p1 = verts[i1];
      const p2 = verts[i2];
      if (!p0 || !p1 || !p2) continue;
      va.set(p0[0], p0[1], p0[2]);
      vb.set(p1[0], p1[1], p1[2]);
      vc.set(p2[0], p2[1], p2[2]);
      if (ray.intersectTriangle(va, vb, vc, false, target)) hits++;
    }
    return hits % 2 === 1;
  }
  return pointInPolygon2D(lx, ly, [[-1, -1], [1, -1], [1, 1], [-1, 1]]);
}

function shapeSpecBounds(spec: FreeformBooleanShapeSpec): [[number, number, number], [number, number, number]] {
  const c = spec.center_m ?? [0, 0, 0];
  if (spec.kind === "box") {
    const s = spec.size_m ?? [spec.width_m ?? 4, spec.depth_m ?? 4, spec.height_m ?? 4];
    return [
      [c[0] - 0.5 * s[0], c[1] - 0.5 * s[1], c[2] - 0.5 * s[2]],
      [c[0] + 0.5 * s[0], c[1] + 0.5 * s[1], c[2] + 0.5 * s[2]],
    ];
  }
  if (spec.kind === "cylinder") {
    const r = spec.radius_m ?? 2;
    const h = spec.height_m ?? 6;
    return [[c[0] - r, c[1] - r, c[2] - 0.5 * h], [c[0] + r, c[1] + r, c[2] + 0.5 * h]];
  }
  if (spec.kind === "twisted_tower") {
    const w = spec.width_m ?? 12;
    const d = spec.depth_m ?? 12;
    const h = spec.height_m ?? 30;
    const rad = 0.5 * Math.hypot(w, d) * Math.max(1, spec.taper_ratio ?? 1);
    return [[c[0] - rad, c[1] - rad, c[2]], [c[0] + rad, c[1] + rad, c[2] + h]];
  }
  if (spec.kind === "mesh" && Array.isArray(spec.vertices_m) && spec.vertices_m.length > 0) {
    let minX = Infinity, minY = Infinity, minZ = Infinity;
    let maxX = -Infinity, maxY = -Infinity, maxZ = -Infinity;
    for (const [x, y, z] of spec.vertices_m) {
      if (x < minX) minX = x;
      if (y < minY) minY = y;
      if (z < minZ) minZ = z;
      if (x > maxX) maxX = x;
      if (y > maxY) maxY = y;
      if (z > maxZ) maxZ = z;
    }
    return [[minX, minY, minZ], [maxX, maxY, maxZ]];
  }
  return [[c[0] - 2, c[1] - 2, c[2] - 2], [c[0] + 2, c[1] + 2, c[2] + 2]];
}

function buildBooleanCsgGeometry(
  recipe: FreeformRecipeSpec | null | undefined,
  wM: number,
  lM: number,
  hM: number,
  detail: HardwareGeometryDetail,
): THREE.BufferGeometry {
  const op = recipe?.boolean_op ?? "difference";
  const shapeA: FreeformBooleanShapeSpec = recipe?.shape_a ?? {
    kind: "box",
    center_m: [0, 0, 0],
    size_m: [wM, lM, hM],
  };
  const shapeB: FreeformBooleanShapeSpec = recipe?.shape_b ?? {
    kind: "cylinder",
    center_m: [0, 0, 0],
    radius_m: Math.max(0.15, Math.min(wM, lM) * 0.28),
    height_m: hM * 1.2,
  };
  const [minA, maxA] = shapeSpecBounds(shapeA);
  const [minB, maxB] = shapeSpecBounds(shapeB);
  const bMin: [number, number, number] = [
    Math.min(minA[0], minB[0]),
    Math.min(minA[1], minB[1]),
    Math.min(minA[2], minB[2]),
  ];
  const bMax: [number, number, number] = [
    Math.max(maxA[0], maxB[0]),
    Math.max(maxA[1], maxB[1]),
    Math.max(maxA[2], maxB[2]),
  ];
  const res = detail === "simplified" ? 16 : 26;
  const dx = Math.max(1e-3, (bMax[0] - bMin[0]) / res);
  const dy = Math.max(1e-3, (bMax[1] - bMin[1]) / res);
  const dz = Math.max(1e-3, (bMax[2] - bMin[2]) / res);
  const occ = new Uint8Array(res * res * res);
  const idxOf = (ix: number, iy: number, iz: number) => (ix * res + iy) * res + iz;

  for (let ix = 0; ix < res; ix++) {
    const x = bMin[0] + (ix + 0.5) * dx;
    for (let iy = 0; iy < res; iy++) {
      const y = bMin[1] + (iy + 0.5) * dy;
      for (let iz = 0; iz < res; iz++) {
        const z = bMin[2] + (iz + 0.5) * dz;
        const inA = pointInShapeSpec([x, y, z], shapeA);
        const inB = pointInShapeSpec([x, y, z], shapeB);
        const inside =
          op === "union" ? inA || inB : op === "intersection" ? inA && inB : inA && !inB;
        if (inside) occ[idxOf(ix, iy, iz)] = 1;
      }
    }
  }

  const positions: number[] = [];
  const emitQuad = (
    p0: [number, number, number],
    p1: [number, number, number],
    p2: [number, number, number],
    p3: [number, number, number],
  ) => {
    positions.push(
      p0[0], p0[1], p0[2], p1[0], p1[1], p1[2], p2[0], p2[1], p2[2],
      p0[0], p0[1], p0[2], p2[0], p2[1], p2[2], p3[0], p3[1], p3[2],
    );
  };
  const hx = 0.5 * dx;
  const hy = 0.5 * dy;
  const hz = 0.5 * dz;
  for (let ix = 0; ix < res; ix++) {
    const cx = bMin[0] + (ix + 0.5) * dx;
    for (let iy = 0; iy < res; iy++) {
      const cy = bMin[1] + (iy + 0.5) * dy;
      for (let iz = 0; iz < res; iz++) {
        if (!occ[idxOf(ix, iy, iz)]) continue;
        const cz = bMin[2] + (iz + 0.5) * dz;
        if (ix === 0 || !occ[idxOf(ix - 1, iy, iz)])
          emitQuad([cx - hx, cy - hy, cz - hz], [cx - hx, cy - hy, cz + hz], [cx - hx, cy + hy, cz + hz], [cx - hx, cy + hy, cz - hz]);
        if (ix === res - 1 || !occ[idxOf(ix + 1, iy, iz)])
          emitQuad([cx + hx, cy - hy, cz - hz], [cx + hx, cy + hy, cz - hz], [cx + hx, cy + hy, cz + hz], [cx + hx, cy - hy, cz + hz]);
        if (iy === 0 || !occ[idxOf(ix, iy - 1, iz)])
          emitQuad([cx - hx, cy - hy, cz - hz], [cx + hx, cy - hy, cz - hz], [cx + hx, cy - hy, cz + hz], [cx - hx, cy - hy, cz + hz]);
        if (iy === res - 1 || !occ[idxOf(ix, iy + 1, iz)])
          emitQuad([cx - hx, cy + hy, cz - hz], [cx - hx, cy + hy, cz + hz], [cx + hx, cy + hy, cz + hz], [cx + hx, cy + hy, cz - hz]);
        if (iz === 0 || !occ[idxOf(ix, iy, iz - 1)])
          emitQuad([cx - hx, cy - hy, cz - hz], [cx - hx, cy + hy, cz - hz], [cx + hx, cy + hy, cz - hz], [cx + hx, cy - hy, cz - hz]);
        if (iz === res - 1 || !occ[idxOf(ix, iy, iz + 1)])
          emitQuad([cx - hx, cy - hy, cz + hz], [cx + hx, cy - hy, cz + hz], [cx + hx, cy + hy, cz + hz], [cx - hx, cy + hy, cz + hz]);
      }
    }
  }
  if (positions.length === 0) {
    return new THREE.BoxGeometry(Math.max(0.1, wM), Math.max(0.1, lM), Math.max(0.1, hM));
  }
  const geom = new THREE.BufferGeometry();
  geom.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  geom.computeVertexNormals();
  return geom;
}

export function buildFreeformBufferGeometry(
  component: EditableModelComponent,
  detail: HardwareGeometryDetail = "detailed",
): THREE.BufferGeometry | null {
  const op = resolveFreeformOperation(component);
  if (!op) return null;
  const g = component.universal!.geometry;
  const recipe = g.freeform_recipe;
  const wM = Math.max(0.1, (g.width_mm ?? 4000) / 1000);
  const lM = Math.max(0.1, (g.length_mm ?? g.width_mm ?? 4000) / 1000);
  const hM = Math.max(0.1, (g.height_mm ?? 4000) / 1000);
  const thkM = Math.max(0.02, ((recipe?.shell_thickness_mm ?? g.thickness_mm ?? 140) / 1000));

  if (op === "freeform_loft") {
    const rawProfiles =
      recipe?.profiles_xy_or_xyz_m && recipe.profiles_xy_or_xyz_m.length >= 2
        ? recipe.profiles_xy_or_xyz_m
        : [
            [[-0.5 * wM, -0.5 * lM], [0.5 * wM, -0.5 * lM], [0.5 * wM, 0.5 * lM], [-0.5 * wM, 0.5 * lM]],
            [[-0.35 * wM, -0.35 * lM], [0.35 * wM, -0.35 * lM], [0.35 * wM, 0.35 * lM], [-0.35 * wM, 0.35 * lM]],
          ];
    const hasZ = (rawProfiles[0]?.[0]?.length ?? 0) >= 3;
    const heights =
      recipe?.heights_m && recipe.heights_m.length === rawProfiles.length
        ? recipe.heights_m
        : rawProfiles.map((_, idx) => (idx / Math.max(1, rawProfiles.length - 1)) * hM);
    const cleaned = rawProfiles.map((p) => dedupeLoopPoints(p));
    const nTarget = Math.max(3, ...cleaned.map((p) => p.length));
    const sameCount = cleaned.every((p) => p.length === nTarget);
    const rings3d: THREE.Vector3[][] = [];
    const rings2d: [number, number][][] = [];
    cleaned.forEach((loop, idx) => {
      let loopN = sameCount ? loop : resampleClosedLoop(loop, nTarget);
      let xy = loopN.map((pt): [number, number] => [pt[0] ?? 0, pt[1] ?? 0]);
      if (signedArea2D(xy) < 0) {
        loopN = [...loopN].reverse();
        xy = [...xy].reverse();
      }
      const zDefault = heights[idx] ?? 0;
      rings3d.push(
        loopN.map((pt) => new THREE.Vector3(pt[0] ?? 0, pt[1] ?? 0, hasZ && pt.length >= 3 ? (pt[2] ?? zDefault) : zDefault)),
      );
      rings2d.push(xy);
    });
    return skinRingsWatertight(rings3d, rings2d[0], rings2d[rings2d.length - 1]);
  }

  if (op === "freeform_revolve") {
    const rawProf =
      recipe?.profile_rz_m && recipe.profile_rz_m.length >= 3
        ? recipe.profile_rz_m
        : [
            [Math.max(0.15, 0.25 * wM), -0.5 * hM],
            [Math.max(0.25, 0.5 * wM), -0.2 * hM],
            [Math.max(0.2, 0.35 * wM), 0.5 * hM],
            [Math.max(0.1, 0.15 * wM), 0.5 * hM],
          ];
    let clean = dedupeLoopPoints(rawProf).map((pt): [number, number] => [Math.max(1e-5, pt[0] ?? 0), pt[1] ?? 0]);
    if (signedArea2D(clean) < 0) clean = clean.reverse();
    const angleDeg = Math.max(1, Math.min(360, recipe?.angle_deg ?? 360));
    const fullRev = angleDeg >= 359.999;
    const segs = Math.max(6, detail === "simplified" ? Math.min(16, recipe?.segments ?? 16) : (recipe?.segments ?? 32));
    const nRings = fullRev ? segs : segs + 1;
    const axis = recipe?.axis ?? "z";
    const rings: THREE.Vector3[][] = [];
    for (let s = 0; s < nRings; s++) {
      const ang = ((fullRev ? s / segs : s / segs) * angleDeg * Math.PI) / 180;
      const ca = Math.cos(ang);
      const sa = Math.sin(ang);
      rings.push(
        clean.map(([r, z]) => {
          if (axis === "y") return new THREE.Vector3(r * ca, z, r * sa);
          if (axis === "x") return new THREE.Vector3(z, r * ca, r * sa);
          return new THREE.Vector3(r * ca, r * sa, z);
        }),
      );
    }
    const flipWinding = axis === "z" || axis === "x";
    if (fullRev) {
      rings.push(rings[0]);
      return skinRingsWatertight(rings, null, null, flipWinding);
    }
    return skinRingsWatertight(rings, clean, clean, flipWinding);
  }

  if (op === "freeform_sweep") {
    const rawSec =
      recipe?.section_xy_m && recipe.section_xy_m.length >= 3
        ? recipe.section_xy_m
        : [
            [-0.5 * thkM, -0.5 * thkM],
            [0.5 * thkM, -0.5 * thkM],
            [0.5 * thkM, 0.5 * thkM],
            [-0.5 * thkM, 0.5 * thkM],
          ];
    let sec = dedupeLoopPoints(rawSec).map((pt): [number, number] => [pt[0] ?? 0, pt[1] ?? 0]);
    if (signedArea2D(sec) < 0) sec = sec.reverse();
    const rawSpine =
      recipe?.spine_points_m && recipe.spine_points_m.length >= 2
        ? recipe.spine_points_m
        : g.centerline_m && g.centerline_m.length >= 2
          ? g.centerline_m
          : [
              [-0.5 * lM, 0, 0] as [number, number, number],
              [0, 0.25 * wM, 0.25 * hM] as [number, number, number],
              [0.5 * lM, 0, 0] as [number, number, number],
            ];
    const segs = Math.max(4, detail === "simplified" ? Math.min(16, recipe?.segments ?? 16) : (recipe?.segments ?? 32));
    const spineVecs = rawSpine.map((p) => new THREE.Vector3(p[0], p[1], p[2]));
    const centers: THREE.Vector3[] = [];
    const tangents: THREE.Vector3[] = [];
    if (spineVecs.length >= 3) {
      const curve = new THREE.CatmullRomCurve3(spineVecs, false, "centripetal");
      for (let i = 0; i <= segs; i++) {
        const u = i / segs;
        centers.push(curve.getPointAt(u));
        tangents.push(curve.getTangentAt(u).normalize());
      }
    } else {
      const p0 = spineVecs[0];
      const p1 = spineVecs[spineVecs.length - 1];
      const tan = p1.clone().sub(p0).normalize();
      for (let i = 0; i <= segs; i++) {
        centers.push(p0.clone().lerp(p1, i / segs));
        tangents.push(tan.clone());
      }
    }
    const t0 = tangents[0];
    const ref = Math.abs(t0.x) < 0.9 ? new THREE.Vector3(1, 0, 0) : new THREE.Vector3(0, 1, 0);
    const nCur = new THREE.Vector3().crossVectors(t0, ref).normalize();
    let bCur = new THREE.Vector3().crossVectors(t0, nCur).normalize();
    let tCur = t0.clone();
    const twistTotal = recipe?.twist_deg ?? 0;
    const rings: THREE.Vector3[][] = [];
    for (let i = 0; i < centers.length; i++) {
      const tNext = tangents[i];
      if (i > 0) {
        const q = new THREE.Quaternion().setFromUnitVectors(tCur, tNext);
        nCur.applyQuaternion(q);
        nCur.addScaledVector(tNext, -nCur.dot(tNext));
        if (nCur.lengthSq() > 1e-12) nCur.normalize();
        bCur = new THREE.Vector3().crossVectors(tNext, nCur).normalize();
      }
      tCur = tNext;
      const tw = THREE.MathUtils.degToRad(twistTotal * (i / Math.max(1, centers.length - 1)));
      const nRot = nCur.clone().multiplyScalar(Math.cos(tw)).addScaledVector(bCur, Math.sin(tw));
      const bRot = nCur.clone().multiplyScalar(-Math.sin(tw)).addScaledVector(bCur, Math.cos(tw));
      rings.push(
        sec.map(([sx, sy]) =>
          centers[i].clone().addScaledVector(nRot, sx).addScaledVector(bRot, sy),
        ),
      );
    }
    return skinRingsWatertight(rings, sec, sec);
  }

  if (op === "freeform_shell") {
    if (recipe?.shell_grid_m && recipe.shell_grid_m.length >= 2 && recipe.shell_grid_m[0].length >= 2) {
      return buildShellGridGeometry(recipe.shell_grid_m, [0, 0, 0], thkM);
    }
    if (g.shell_grid && g.shell_grid.length >= 2 && g.shell_grid[0].length >= 2) {
      return buildShellGridGeometry(g.shell_grid, component.transform?.position ?? [0, 0, 0], thkM);
    }
    const rows = 5;
    const cols = 5;
    const fallbackGrid: [number, number, number][][] = [];
    for (let r = 0; r < rows; r++) {
      const u = r / (rows - 1);
      const x = (u - 0.5) * wM;
      const row: [number, number, number][] = [];
      for (let c = 0; c < cols; c++) {
        const v = c / (cols - 1);
        const y = (v - 0.5) * lM;
        const z = 0.25 * hM * Math.sin(u * Math.PI) * Math.sin(v * Math.PI);
        row.push([x, y, z]);
      }
      fallbackGrid.push(row);
    }
    return buildShellGridGeometry(fallbackGrid, [0, 0, 0], thkM);
  }

  if (op === "freeform_boolean") {
    return buildBooleanCsgGeometry(recipe, wM, lM, hM, detail);
  }

  return null;
}

function buildInlineNativeMeshGeometry(component: EditableModelComponent): THREE.BufferGeometry | null {
  const metaMesh = component.metadata?._native_mesh;
  const uniMesh = (component.universal as { _native_mesh?: unknown } | undefined)?._native_mesh;
  const raw = (metaMesh ?? uniMesh) as
    | { positions?: number[][]; triangles?: number[][]; vertices?: number[][]; faces?: number[][] }
    | undefined;
  if (!raw || typeof raw !== "object") return null;
  const pts = Array.isArray(raw.positions) ? raw.positions : Array.isArray(raw.vertices) ? raw.vertices : null;
  const tris = Array.isArray(raw.triangles) ? raw.triangles : Array.isArray(raw.faces) ? raw.faces : null;
  if (!pts || !tris || pts.length < 3 || tris.length < 1) return null;
  const posArr = new Float32Array(pts.length * 3);
  for (let i = 0; i < pts.length; i++) {
    posArr[i * 3] = Number(pts[i][0]) || 0;
    posArr[i * 3 + 1] = Number(pts[i][1]) || 0;
    posArr[i * 3 + 2] = Number(pts[i][2]) || 0;
  }
  const idxArr = new Uint32Array(tris.length * 3);
  for (let i = 0; i < tris.length; i++) {
    idxArr[i * 3] = tris[i][0] ?? 0;
    idxArr[i * 3 + 1] = tris[i][1] ?? 0;
    idxArr[i * 3 + 2] = tris[i][2] ?? 0;
  }
  const geom = new THREE.BufferGeometry();
  geom.setAttribute("position", new THREE.BufferAttribute(posArr, 3));
  geom.setIndex(new THREE.BufferAttribute(idxArr, 1));
  geom.computeVertexNormals();
  return geom;
}

export function resolveComponentBufferGeometry(
  component: EditableModelComponent,
  detail: HardwareGeometryDetail,
): { bufferGeometry: THREE.BufferGeometry; localTransform?: THREE.Matrix4; geometryIncludesScale?: boolean } | null {
  const geometry = component.geometry;
  const batchedRaw = component.metadata?.batched_segments ?? component.metadata?.segments;
  if (Array.isArray(batchedRaw) && batchedRaw.length > 0) {
    const layer = String(component.layer_group ?? component.category ?? "");
    const batchedRadial =
      layer === "rebar_cages"
        ? 10
        : /cable|pt_duct|pipe|utilit/i.test(layer)
          ? 14
          : 12;
    const merged = buildBatchedSegmentsGeometry(
      batchedRaw as BatchedSegment[],
      component.transform.position,
      component.transform.rotation_deg,
      batchedRadial,
      componentRotationOrder(component),
    );
    if (merged) {
      return { bufferGeometry: merged };
    }
  }
  let native: THREE.BufferGeometry | null = null;
  try {
    native = nativeGeometry(component, detail);
  } catch {
    native = null;
  }
  const inlineNative = native ? null : buildInlineNativeMeshGeometry(component);
  const hasUniversalGeom = Boolean(component.universal?.geometry && component.universal?.identity);
  const sharedHardwareGeom =
    native ??
    inlineNative ??
    (hasUniversalGeom
      ? (buildFreeformBufferGeometry(component, detail) ??
        catalogPartGeometry(component) ??
        getSharedTempWorksGeometry(component, detail) ??
        getSharedSpecialInfraGeometry(component, detail) ??
        getSharedTransportGeometry(component, detail) ??
        getSharedMepGeometry(component, detail) ??
        getSharedArchGeometry(component, detail) ??
        getSharedStructuralGeometry(component, detail) ??
        getSharedGeotechGeometry(component, detail) ??
        getSharedDetailingGeometry(component, detail) ??
        getSharedHardwareGeometry(component, detail))
      : null);

  if (sharedHardwareGeom) {
    return { bufferGeometry: sharedHardwareGeom, geometryIncludesScale: Boolean(native) };
  }
  if (geometry.kind === "cad_mesh") {
    return { bufferGeometry: cadBufferGeometry(geometry) };
  }
  if (geometry.kind === "extrusion" && Array.isArray(geometry.footprint_xy) && geometry.footprint_xy.length >= 3) {
    const shape = new THREE.Shape();
    geometry.footprint_xy.forEach(([x, y], index) => {
      if (index === 0) shape.moveTo(x, y);
      else shape.lineTo(x, y);
    });
    shape.closePath();
    const depth = Math.max(0.02, Number(geometry.height_m ?? geometry.size?.[2] ?? 1));
    const extruded = new THREE.ExtrudeGeometry(shape, { depth, bevelEnabled: false, curveSegments: 24 });
    extruded.translate(0, 0, -depth / 2);
    return { bufferGeometry: extruded };
  }
  if (geometry.kind === "box" || geometry.kind === "extrusion") {
    return { bufferGeometry: new THREE.BoxGeometry(...geometry.size) };
  }
  if (geometry.kind === "cylinder" || geometry.kind === "sweep") {
    const start = new THREE.Vector3().fromArray(geometry.start);
    const end = new THREE.Vector3().fromArray(geometry.end);
    const direction = end.clone().sub(start);
    const cyl = new THREE.CylinderGeometry(geometry.radius_m, geometry.radius_m, direction.length(), 40);
    const localTransform = new THREE.Matrix4().compose(
      start.add(end).multiplyScalar(0.5),
      new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), direction.normalize()),
      new THREE.Vector3(1, 1, 1),
    );
    return { bufferGeometry: cyl, localTransform };
  }
  return null;
}

const FALLBACK_MATERIAL = { color: "#94a3b8", roughness: 0.8, metalness: 0.1 } as const;

/** Component meshes retain the document's east/north/up axes. */
export function componentObject(
  component: EditableModelComponent,
  options?: { detail?: HardwareGeometryDetail },
): THREE.Group {
  const detail = options?.detail ?? "detailed";
  const group = new THREE.Group();
  group.userData.componentId = component.id;
  group.position.fromArray(component.transform.position);
  group.rotation.order = componentRotationOrder(component);
  group.rotation.set(...component.transform.rotation_deg.map(THREE.MathUtils.degToRad) as [number, number, number]);
  group.scale.fromArray(component.transform.scale);
  const material = new THREE.MeshStandardMaterial({
    color: component.material?.color || FALLBACK_MATERIAL.color,
    roughness: component.material?.roughness ?? FALLBACK_MATERIAL.roughness,
    metalness: component.material?.metalness ?? FALLBACK_MATERIAL.metalness,
  });
  const native = nativeGeometry(component, detail);
  // Native geometry already includes the instance scale.
  if (native) group.scale.setScalar(1);
  const resolved = resolveComponentBufferGeometry(component, detail);
  if (!resolved) {
    material.dispose();
    throw new Error("External model assets are not supported in the sandbox.");
  }

  const instanceMatrices = extractInstanceTransforms(component);
  let mesh: THREE.Mesh;
  if (instanceMatrices.length >= 2) {
    const instanced = new THREE.InstancedMesh(resolved.bufferGeometry, material, instanceMatrices.length);
    for (let i = 0; i < instanceMatrices.length; i++) {
      const m = resolved.localTransform
        ? instanceMatrices[i].clone().multiply(resolved.localTransform)
        : instanceMatrices[i];
      instanced.setMatrixAt(i, m);
    }
    instanced.instanceMatrix.needsUpdate = true;
    instanced.computeBoundingBox();
    instanced.computeBoundingSphere();
    instanced.userData.isInstancedHardware = true;
    instanced.userData.omitEdges = true;
    mesh = instanced;
  } else {
    mesh = new THREE.Mesh(resolved.bufferGeometry, material);
    if (resolved.localTransform) {
      mesh.applyMatrix4(resolved.localTransform);
    }
    if (isMicroHardwareOrInstanced(component, 1)) {
      mesh.userData.omitEdges = true;
    }
  }
  mesh.castShadow = true; mesh.receiveShadow = true;
  group.add(mesh);
  return group;
}

export function componentBatchSignature(component: EditableModelComponent): string | null {
  if (extractInstanceTransforms(component).length >= 2) return null;
  const matKey = componentMaterialKey(component);
  const freeformSig = freeformGeometrySignature(component, "detailed");
  if (freeformSig) {
    return `${freeformSig}::${matKey}`;
  }
  const typeId =
    component.type_id ??
    (typeof component.metadata?.type_id === "string" ? component.metadata.type_id : null) ??
    (component.universal?.identity?.catalog_id && component.universal?.geometry
      ? `${component.universal.identity.catalog_id}:${component.universal.identity.variant ?? ""}`
      : null);
  if (typeId) {
    return `type|${typeId}|${matKey}`;
  }
  const u = component.universal;
  if (u?.identity?.catalog_id && u?.geometry) {
    return `u|${u.identity.catalog_id}|${u.identity.variant ?? ""}|${matKey}`;
  }
  if (component.geometry?.kind === "box") {
    return `box|${component.category}|${component.geometry.size.join("x")}|${matKey}`;
  }
  return null;
}

export function componentMaterialKey(component: EditableModelComponent): string {
  const color = (component.material?.color || FALLBACK_MATERIAL.color).toLowerCase();
  const roughness = Number(component.material?.roughness ?? FALLBACK_MATERIAL.roughness).toFixed(2);
  const metalness = Number(component.material?.metalness ?? FALLBACK_MATERIAL.metalness).toFixed(2);
  return `${color}:${roughness}:${metalness}`;
}

export function componentTypePoolKey(component: EditableModelComponent): string | null {
  if (extractInstanceTransforms(component).length >= 2) return null;
  const matKey = componentMaterialKey(component);
  const freeformSig = freeformGeometrySignature(component, "detailed");
  if (freeformSig) {
    return `${freeformSig}::${matKey}`;
  }
  const typeId =
    component.type_id ??
    (typeof component.metadata?.type_id === "string" ? component.metadata.type_id : null) ??
    (component.universal?.identity?.catalog_id && component.universal?.geometry
      ? `${component.universal.identity.catalog_id}:${component.universal.identity.variant ?? ""}`
      : null);
  if (typeId) {
    return `${typeId}::${matKey}`;
  }
  return componentBatchSignature(component);
}

export function ensureGeometryBvh(geometry: THREE.BufferGeometry): MeshBVH | null {
  const pos = geometry.getAttribute("position");
  if (!pos || pos.count < 3) return null;
  const bvhGeom = geometry as THREE.BufferGeometry & {
    boundsTree?: MeshBVH;
    computeBoundsTree?: typeof computeBoundsTree;
    disposeBoundsTree?: typeof disposeBoundsTree;
  };
  if (!bvhGeom.boundsTree) {
    if (typeof bvhGeom.computeBoundsTree !== "function") {
      bvhGeom.computeBoundsTree = computeBoundsTree;
    }
    if (typeof bvhGeom.disposeBoundsTree !== "function") {
      bvhGeom.disposeBoundsTree = disposeBoundsTree;
    }
    try {
      bvhGeom.boundsTree = new MeshBVH(geometry);
    } catch {
      return null;
    }
  }
  return bvhGeom.boundsTree ?? null;
}

export function disposeGeometryBvh(geometry: THREE.BufferGeometry): void {
  const bvhGeom = geometry as THREE.BufferGeometry & {
    boundsTree?: MeshBVH;
    disposeBoundsTree?: typeof disposeBoundsTree;
  };
  if (bvhGeom.boundsTree) {
    if (typeof bvhGeom.disposeBoundsTree === "function") {
      bvhGeom.disposeBoundsTree();
    } else {
      bvhGeom.boundsTree = undefined;
    }
  }
}

export function installBvhRaycast(mesh: THREE.Mesh): void {
  mesh.raycast = acceleratedRaycast;
  ensureGeometryBvh(mesh.geometry);
}

export interface PooledInstancedBucket {
  poolKey: string;
  typeId: string;
  materialKey: string;
  prototype: EditableModelComponent;
  components: EditableModelComponent[];
  occurrenceIds: string[];
}

export function partitionComponentsForPooledInstancing(
  componentsOrDoc: EditableModelComponent[] | EditableModelDocument,
  minPoolSize = 2,
): {
  pools: PooledInstancedBucket[];
  singles: EditableModelComponent[];
} {
  const components = Array.isArray(componentsOrDoc)
    ? componentsOrDoc
    : expandOccurrencePatterns(componentsOrDoc);
  const grouped = new Map<string, EditableModelComponent[]>();
  const singles: EditableModelComponent[] = [];

  for (const comp of components) {
    const key = componentTypePoolKey(comp);
    if (!key) {
      singles.push(comp);
      continue;
    }
    const list = grouped.get(key) ?? [];
    list.push(comp);
    grouped.set(key, list);
  }

  const pools: PooledInstancedBucket[] = [];
  for (const [poolKey, list] of grouped.entries()) {
    if (list.length < minPoolSize) {
      singles.push(...list);
      continue;
    }
    const proto = list[0];
    const typeId =
      proto.type_id ??
      (typeof proto.metadata?.type_id === "string" ? proto.metadata.type_id : poolKey.split("::")[0]);
    pools.push({
      poolKey,
      typeId,
      materialKey: componentMaterialKey(proto),
      prototype: proto,
      components: list,
      occurrenceIds: list.map((c) => c.occurrence_id ?? c.id),
    });
  }

  return { pools, singles };
}

/**
 * Build a Three.js scene group for multiple document components, batching identical repeated
 * components (count >= 2) into THREE.InstancedMesh draw calls without EdgesGeometry on micro-hardware.
 */
export function buildInstancedComponentsGroup(
  components: EditableModelComponent[],
  options?: { detail?: HardwareGeometryDetail },
): THREE.Group {
  const detail = options?.detail ?? "detailed";
  const root = new THREE.Group();
  const buckets = new Map<string, EditableModelComponent[]>();
  const unbatched: EditableModelComponent[] = [];

  for (const comp of components) {
    const sig = componentBatchSignature(comp);
    if (!sig) {
      unbatched.push(comp);
      continue;
    }
    const list = buckets.get(sig) ?? [];
    list.push(comp);
    buckets.set(sig, list);
  }

  for (const [, groupComps] of buckets) {
    if (groupComps.length < 2) {
      unbatched.push(...groupComps);
      continue;
    }
    const proto = groupComps[0];
    const resolved = resolveComponentBufferGeometry(proto, detail);
    if (!resolved) {
      unbatched.push(...groupComps);
      continue;
    }
    const material = new THREE.MeshStandardMaterial({
      color: proto.material?.color || FALLBACK_MATERIAL.color,
      roughness: proto.material?.roughness ?? FALLBACK_MATERIAL.roughness,
      metalness: proto.material?.metalness ?? FALLBACK_MATERIAL.metalness,
    });
    const instanced = new THREE.InstancedMesh(resolved.bufferGeometry, material, groupComps.length);
    installBvhRaycast(instanced);
    const hasNative = Boolean(nativeGeometry(proto, detail));
    const dummy = new THREE.Object3D();
    for (let i = 0; i < groupComps.length; i++) {
      const c = groupComps[i];
      dummy.position.fromArray(c.transform.position);
      dummy.rotation.order = componentRotationOrder(c);
      dummy.rotation.set(
        ...(c.transform.rotation_deg.map(THREE.MathUtils.degToRad) as [number, number, number]),
      );
      if (hasNative) dummy.scale.setScalar(1);
      else dummy.scale.fromArray(c.transform.scale);
      dummy.updateMatrix();
      const mat = resolved.localTransform
        ? dummy.matrix.clone().multiply(resolved.localTransform)
        : dummy.matrix;
      instanced.setMatrixAt(i, mat);
    }
    instanced.instanceMatrix.needsUpdate = true;
    instanced.computeBoundingBox();
    instanced.computeBoundingSphere();
    instanced.userData.componentIds = groupComps.map((c) => c.id);
    instanced.userData.occurrenceIds = groupComps.map((c) => c.occurrence_id ?? c.id);
    instanced.userData.isInstancedHardware = true;
    instanced.userData.omitEdges = true;
    instanced.castShadow = true;
    instanced.receiveShadow = true;
    root.add(instanced);
  }

  for (const comp of unbatched) {
    root.add(componentObject(comp, options));
  }
  return root;
}

export function releaseComponentObject(root: THREE.Object3D) {
  root.traverse((object) => {
    if (object instanceof THREE.Sprite) { object.material.map?.dispose(); object.material.dispose(); }
    if (object instanceof THREE.Line || object instanceof THREE.LineSegments) {
      object.geometry?.dispose();
      const materials = Array.isArray(object.material) ? object.material : [object.material];
      materials.forEach((material) => material?.dispose());
    }
    if (object instanceof THREE.InstancedMesh) {
      object.dispose();
    }
    if (object instanceof THREE.Mesh) {
      if (!object.geometry.userData?.sharedHardware) {
        disposeGeometryBvh(object.geometry);
        object.geometry.dispose();
      }
      const materials = Array.isArray(object.material) ? object.material : [object.material];
      materials.forEach((material) => material.dispose());
    }
  });
}

/** Map a structural utilization ratio (0..1+) to a standard engineering heatmap hex color. */
export function utilizationHeatmapHex(utilization: number): string {
  if (!Number.isFinite(utilization)) return "#64748B";
  if (utilization < 0.60) return "#10B981"; // Emerald: comfortable reserve
  if (utilization <= 0.85) return "#F59E0B"; // Amber: normal design range
  if (utilization <= 1.00) return "#F97316"; // Orange: near capacity
  return "#EF4444"; // Crimson: over-utilized / FAIL
}

/** Rotation used only by the grid renderer: ENU -> Three east/up/south. */
export const ENU_TO_GRID = new THREE.Matrix4().makeRotationX(-Math.PI / 2);
