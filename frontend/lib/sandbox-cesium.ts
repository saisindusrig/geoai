import * as THREE from "three";
import { readPlatform, platformMembers } from "./parametric-platform";
import type * as CesiumTypes from "cesium";
import type { EditableModelComponent, EditableModelDocument } from "@/lib/types";
import { expandOccurrencePatterns, isComponentVisibleInUnifiedLayers } from "@/lib/editable-model";
import type { XrayMode } from "@/stores/projectStore";
import { isComponentDisplayVisible, useProjectStore } from "@/stores/projectStore";
import {
  componentObject,
  componentRotationOrder,
  freeformGeometrySignature,
  releaseComponentObject,
  utilizationHeatmapHex,
} from "@/lib/sandbox-geometry";
import { nativeKey } from "@/lib/native-catalog";
import { hardwareGeometrySignature } from "@/lib/hardware-geometry";
import { detailingGeometrySignature } from "@/lib/detailing-geometry";
import { geotechGeometrySignature } from "@/lib/geotech-geometry";
import { structuralGeometrySignature } from "@/lib/structural-geometry";
import { archGeometrySignature } from "@/lib/arch-geometry";
import { mepGeometrySignature } from "@/lib/mep-geometry";
import { transportGeometrySignature } from "@/lib/transport-geometry";
import { specialInfraGeometrySignature } from "@/lib/special-infra-geometry";
import { tempWorksGeometrySignature } from "@/lib/temp-works-geometry";
import { clipGeometry, clipPlanes, type AnalysisClip } from "./editor-clipping";
import {
  componentRole,
  componentDisplayName,
  classifyComponentTier,
  ENGINEERING_TIER_ORDER,
} from "./component-presentation";
import { displayMaterial } from "./display-material";

const INTERNAL_LAYERS = new Set([
  "rebar_cages",
  "pt_ducts",
  "gusset_plates",
  "bolts_fasteners",
  "shear_studs",
  "base_plates",
  "expansion_joints",
]);
const STEEL_LAYERS = new Set(["steel", "trusses", "bracing", "cables", "bearings", "girders", "diaphragms", "railings", "lighting"]);
const CONCRETE_LAYERS = new Set([
  "piers", "pier_caps", "columns", "column", "beams", "beam", "shear_core", "core",
  "deck", "slabs", "slab", "cantilevers", "stairs", "ramps", "pile_caps", "footings",
  "raft", "plinth_beams", "abutments", "wingwalls", "concrete", "foundation", "foundations", "blinding", "grout_pad", "manhole",
]);
const ENVELOPE_LAYERS = new Set(["cladding", "glazing", "facade", "roofing", "shells", "thin_shell", "tensile_roof", "wall", "partition", "door", "window", "barriers", "barrier", "asphalt", "road", "markings", "shoulder", "railings"]);

export const DCR_HEATMAP_EMERALD = "#10B981";
export const DCR_HEATMAP_AMBER = "#F59E0B";
export const DCR_HEATMAP_CRIMSON = "#EF4444";

/**
 * Display-only FEA DCR heatmap palette:
 * - 0.00–0.70 -> emerald (#10B981)
 * - 0.70–0.95 -> amber (#F59E0B)
 * - > 0.95    -> crimson (#EF4444)
 */
export function dcrHeatmapHex(dcr: number): string {
  if (!Number.isFinite(dcr)) return "#64748B";
  if (dcr <= 0.70) return DCR_HEATMAP_EMERALD;
  if (dcr <= 0.95) return DCR_HEATMAP_AMBER;
  return DCR_HEATMAP_CRIMSON;
}

/**
 * Resolve solved FEA DCR telemetry attached directly to a compiled component
 * (or fallback to the store's componentUtilizations lookup map).
 */
export function resolveComponentDcr(
  component: EditableModelComponent,
  componentUtilizations?: Record<string, { utilization: number }>,
): number | null {
  const meta = component.metadata;
  const metaCandidates = [meta?.dcr, meta?.governing_dcr, meta?.utilization_ratio];
  for (const val of metaCandidates) {
    if (typeof val === "number" && Number.isFinite(val) && val >= 0) {
      return val;
    }
  }
  const bimVal = component.universal?.bim?.properties?.CodeUtilizationRatio;
  if (typeof bimVal === "number" && Number.isFinite(bimVal) && bimVal >= 0) {
    return bimVal;
  }
  const entry = componentUtilizations?.[component.name] ?? componentUtilizations?.[component.id];
  if (entry && typeof entry.utilization === "number" && Number.isFinite(entry.utilization) && entry.utilization >= 0) {
    return entry.utilization;
  }
  return null;
}

export function resolveComponentDisplayAlpha(
  component: EditableModelComponent,
  ghost: boolean,
  xrayMode: XrayMode = "off",
  displayOpacity: Record<string, number> = {},
  groundOpacity = 1.0,
): number {
  if (ghost) return 0.25;
  if (typeof displayOpacity[component.id] === "number") {
    return Math.max(0.1, Math.min(1, displayOpacity[component.id]));
  }
  const cat = component.category.toLowerCase();
  const isEarthworkLayer =
    component.material_family === "earthwork" ||
    cat === "grading" ||
    cat === "excavation" ||
    cat === "backfill";
  if (groundOpacity < 0.99 && isEarthworkLayer) {
    return Math.max(0.08, Math.min(1.0, groundOpacity));
  }
  if (xrayMode === "concrete") {
    if (INTERNAL_LAYERS.has(cat) || STEEL_LAYERS.has(cat) || Boolean(component.metadata?.steel_profile)) return 1.0;
    if (CONCRETE_LAYERS.has(cat) || component.material_family === "concrete") return 0.22;
    if (ENVELOPE_LAYERS.has(cat)) return 0.16;
    if (cat === "excavation" || cat === "grading") return 0.15;
    return 0.3;
  }
  if (xrayMode === "envelope") {
    if (ENVELOPE_LAYERS.has(cat) || component.structural_tier === "outer_envelope_finishes") return 0.15;
    return 1.0;
  }
  return 1.0;
}

function createComponentShaderAppearance(
  Cesium: typeof CesiumTypes,
  translucent: boolean,
  visualMetal: boolean,
  visualGlazed: boolean,
) {
  const f0 = visualMetal ? "0.72" : visualGlazed ? "0.28" : "0.04";
  const iblWeight = visualMetal ? "0.42" : visualGlazed ? "0.48" : "0.08";
  const shininess = Math.max(4, 48 * (1 - (visualMetal ? 0.38 : visualGlazed ? 0.25 : 0.92))).toFixed(1);
  const specWeight = (visualMetal ? 0.22 : visualGlazed ? 0.26 : 0.015).toFixed(3);
  const grainScale = visualMetal || visualGlazed ? "0.008*grain" : "0.022*grain";

  const appearance = new Cesium.PerInstanceColorAppearance({
    translucent,
    closed: true,
    vertexShaderSource: `in vec3 position3DHigh; in vec3 position3DLow; in vec3 normal; in vec4 color; in float batchId; in vec3 surfacePosition;
      out vec3 v_positionEC; out vec3 v_normalEC; out vec4 v_color; out vec3 v_surface;
      void main(){vec4 p=czm_computePosition();v_positionEC=(czm_modelViewRelativeToEye*p).xyz;v_normalEC=czm_normal*normal;v_color=color;v_surface=surfacePosition;gl_Position=czm_modelViewProjectionRelativeToEye*p;}`,
    // Display finish + sky-dome / warm ground-bounce IBL only; no engineering material properties are inferred.
    fragmentShaderSource: `uniform vec4 u_splitPlaneEC; uniform float u_splitClipActive;
      in vec3 v_positionEC; in vec3 v_normalEC; in vec4 v_color; in vec3 v_surface;
      void main() {
        if (u_splitClipActive > 0.5 && dot(v_positionEC, u_splitPlaneEC.xyz) + u_splitPlaneEC.w < 0.0) { discard; }
        vec3 n = normalize(v_normalEC); vec3 eye = normalize(-v_positionEC);
        vec4 c = czm_gammaCorrect(v_color);
        float diffuse = 0.32 + 0.56 * max(dot(n, normalize(vec3(-0.4, 0.6, 0.8))), 0.0) + 0.20 * max(dot(n, normalize(vec3(0.7, -0.2, 0.4))), 0.0);
        vec3 refl = reflect(-eye, n);
        float skyFactor = clamp(refl.z * 0.5 + 0.5, 0.0, 1.0);
        vec3 iblSkyBounce = mix(vec3(0.32, 0.26, 0.21), vec3(0.58, 0.76, 0.96), skyFactor);
        float fresnel = ${f0} + (1.0 - ${f0}) * pow(1.0 - max(dot(n, eye), 0.0), 4.0);
        float shine = pow(max(dot(reflect(-normalize(vec3(-0.4, 0.6, 0.8)), n), eye), 0.0), ${shininess});
        float grain = fract(sin(dot(floor(v_surface*240.0),vec3(12.9898,78.233,45.164)))*43758.5453)-0.5;
        vec3 lit = mix(c.rgb * (diffuse + ${grainScale}), iblSkyBounce * mix(vec3(1.0), c.rgb, ${visualMetal ? "0.75" : "0.25"}), fresnel * ${iblWeight});
        out_FragColor = vec4(lit + vec3(shine * ${specWeight}), c.a);
      }`,
  });
  (appearance as unknown as { uniforms?: Record<string, unknown> }).uniforms = {
    u_splitPlaneEC: typeof Cesium.Cartesian4 === "function" ? new Cesium.Cartesian4(1, 0, 0, 0) : { x: 1, y: 0, z: 0, w: 0 },
    u_splitClipActive: 0.0,
  };
  return appearance;
}

export interface CesiumPickPayload {
  entity?: CesiumTypes.Entity;
  editableComponentId: string;
  occurrenceId: string;
  patternId: string | null;
  typeId: string | null;
  zoneId: string | null;
  assemblyId: string | null;
  hostComponentId: string | null;
}

export interface SandboxPickHit {
  payload: CesiumPickPayload;
  primitive: CesiumTypes.Primitive | null;
  distanceM: number;
}

export interface SandboxPickIndex {
  enuInv0: number; enuInv1: number; enuInv2: number;
  enuInv4: number; enuInv5: number; enuInv6: number;
  enuInv8: number; enuInv9: number; enuInv10: number;
  enuInv12: number; enuInv13: number; enuInv14: number;
  count: number;
  enuAabb: Float32Array;
  invAffine: Float32Array;
  unitExtents: Float32Array;
  payloads: CesiumPickPayload[];
  primitiveIndices: Int32Array;
  primitives: Array<CesiumTypes.Primitive | null>;
  nodeBounds: Float32Array;
  nodeMeta: Int32Array;
  order: Int32Array;
  rootNode: number;
}

function invertRigidOrGeneral4x4(m: ArrayLike<number>): Float64Array {
  const out = new Float64Array(16);
  const a00 = m[0], a01 = m[1], a02 = m[2], a03 = m[3];
  const a10 = m[4], a11 = m[5], a12 = m[6], a13 = m[7];
  const a20 = m[8], a21 = m[9], a22 = m[10], a23 = m[11];
  const a30 = m[12], a31 = m[13], a32 = m[14], a33 = m[15];
  const b00 = a00 * a11 - a01 * a10;
  const b01 = a00 * a12 - a02 * a10;
  const b02 = a00 * a13 - a03 * a10;
  const b03 = a01 * a12 - a02 * a11;
  const b04 = a01 * a13 - a03 * a11;
  const b05 = a02 * a13 - a03 * a12;
  const b06 = a20 * a31 - a21 * a30;
  const b07 = a20 * a32 - a22 * a30;
  const b08 = a20 * a33 - a23 * a30;
  const b09 = a21 * a32 - a22 * a31;
  const b10 = a21 * a33 - a23 * a31;
  const b11 = a22 * a33 - a23 * a32;
  let det = b00 * b11 - b01 * b10 + b02 * b09 + b03 * b08 - b04 * b07 + b05 * b06;
  if (!Number.isFinite(det) || Math.abs(det) < 1e-18) {
    out[0] = 1; out[5] = 1; out[10] = 1; out[15] = 1;
    return out;
  }
  det = 1.0 / det;
  out[0] = (a11 * b11 - a12 * b10 + a13 * b09) * det;
  out[1] = (a02 * b10 - a01 * b11 - a03 * b09) * det;
  out[2] = (a31 * b05 - a32 * b04 + a33 * b03) * det;
  out[3] = (a22 * b04 - a21 * b05 - a23 * b03) * det;
  out[4] = (a12 * b08 - a10 * b11 - a13 * b07) * det;
  out[5] = (a00 * b11 - a02 * b08 + a03 * b07) * det;
  out[6] = (a32 * b02 - a30 * b05 - a33 * b01) * det;
  out[7] = (a20 * b05 - a22 * b02 + a23 * b01) * det;
  out[8] = (a10 * b10 - a11 * b08 + a13 * b06) * det;
  out[9] = (a01 * b08 - a00 * b10 - a03 * b06) * det;
  out[10] = (a30 * b04 - a31 * b02 + a33 * b00) * det;
  out[11] = (a21 * b02 - a20 * b04 - a23 * b00) * det;
  out[12] = (a11 * b07 - a10 * b09 - a12 * b06) * det;
  out[13] = (a00 * b09 - a01 * b07 + a02 * b06) * det;
  out[14] = (a31 * b01 - a30 * b03 - a32 * b00) * det;
  out[15] = (a20 * b03 - a21 * b01 + a22 * b00) * det;
  return out;
}

class SandboxPickBuilder {
  count = 0;
  capacity = 64;
  enuAabb = new Float32Array(64 * 6);
  invAffine = new Float32Array(64 * 12);
  unitExtents = new Float32Array(64 * 6);
  payloads: CesiumPickPayload[] = [];
  primitiveIndices = new Int32Array(64);
  primitives: Array<CesiumTypes.Primitive | null> = [];
  private invScratch = new THREE.Matrix4();

  private ensureCapacity() {
    if (this.count < this.capacity) return;
    const nextCap = this.capacity * 2;
    const nextAabb = new Float32Array(nextCap * 6);
    nextAabb.set(this.enuAabb);
    this.enuAabb = nextAabb;
    const nextInv = new Float32Array(nextCap * 12);
    nextInv.set(this.invAffine);
    this.invAffine = nextInv;
    const nextUnit = new Float32Array(nextCap * 6);
    nextUnit.set(this.unitExtents);
    this.unitExtents = nextUnit;
    const nextPrim = new Int32Array(nextCap);
    nextPrim.set(this.primitiveIndices);
    this.primitiveIndices = nextPrim;
    this.capacity = nextCap;
  }

  add(
    localToEnu: THREE.Matrix4,
    uMinX: number, uMinY: number, uMinZ: number,
    uMaxX: number, uMaxY: number, uMaxZ: number,
    payload: CesiumPickPayload,
    primitiveIdx: number,
  ) {
    this.ensureCapacity();
    const idx = this.count++;
    const e = localToEnu.elements;
    const ucx = 0.5 * (uMinX + uMaxX);
    const ucy = 0.5 * (uMinY + uMaxY);
    const ucz = 0.5 * (uMinZ + uMaxZ);
    const hx = 0.5 * Math.max(1e-4, uMaxX - uMinX);
    const hy = 0.5 * Math.max(1e-4, uMaxY - uMinY);
    const hz = 0.5 * Math.max(1e-4, uMaxZ - uMinZ);

    const ecx = e[0] * ucx + e[4] * ucy + e[8] * ucz + e[12];
    const ecy = e[1] * ucx + e[5] * ucy + e[9] * ucz + e[13];
    const ecz = e[2] * ucx + e[6] * ucy + e[10] * ucz + e[14];
    const ehx = Math.abs(e[0]) * hx + Math.abs(e[4]) * hy + Math.abs(e[8]) * hz;
    const ehy = Math.abs(e[1]) * hx + Math.abs(e[5]) * hy + Math.abs(e[9]) * hz;
    const ehz = Math.abs(e[2]) * hx + Math.abs(e[6]) * hy + Math.abs(e[10]) * hz;

    const a6 = idx * 6;
    this.enuAabb[a6] = ecx - ehx;
    this.enuAabb[a6 + 1] = ecy - ehy;
    this.enuAabb[a6 + 2] = ecz - ehz;
    this.enuAabb[a6 + 3] = ecx + ehx;
    this.enuAabb[a6 + 4] = ecy + ehy;
    this.enuAabb[a6 + 5] = ecz + ehz;

    this.unitExtents[a6] = uMinX;
    this.unitExtents[a6 + 1] = uMinY;
    this.unitExtents[a6 + 2] = uMinZ;
    this.unitExtents[a6 + 3] = uMaxX;
    this.unitExtents[a6 + 4] = uMaxY;
    this.unitExtents[a6 + 5] = uMaxZ;

    this.invScratch.copy(localToEnu).invert();
    const inv = this.invScratch.elements;
    const i12 = idx * 12;
    this.invAffine[i12] = inv[0]; this.invAffine[i12 + 1] = inv[4]; this.invAffine[i12 + 2] = inv[8]; this.invAffine[i12 + 3] = inv[12];
    this.invAffine[i12 + 4] = inv[1]; this.invAffine[i12 + 5] = inv[5]; this.invAffine[i12 + 6] = inv[9]; this.invAffine[i12 + 7] = inv[13];
    this.invAffine[i12 + 8] = inv[2]; this.invAffine[i12 + 9] = inv[6]; this.invAffine[i12 + 10] = inv[10]; this.invAffine[i12 + 11] = inv[14];

    this.payloads.push(payload);
    this.primitiveIndices[idx] = primitiveIdx;
  }

  build(enu: CesiumTypes.Matrix4): SandboxPickIndex {
    const enuInv = invertRigidOrGeneral4x4(enu as unknown as ArrayLike<number>);
    const n = this.count;
    const order = new Int32Array(n);
    for (let i = 0; i < n; i += 1) order[i] = i;

    if (n === 0) {
      return {
        enuInv0: enuInv[0], enuInv1: enuInv[1], enuInv2: enuInv[2],
        enuInv4: enuInv[4], enuInv5: enuInv[5], enuInv6: enuInv[6],
        enuInv8: enuInv[8], enuInv9: enuInv[9], enuInv10: enuInv[10],
        enuInv12: enuInv[12], enuInv13: enuInv[13], enuInv14: enuInv[14],
        count: 0,
        enuAabb: this.enuAabb.subarray(0, 0),
        invAffine: this.invAffine.subarray(0, 0),
        unitExtents: this.unitExtents.subarray(0, 0),
        payloads: this.payloads,
        primitiveIndices: this.primitiveIndices.subarray(0, 0),
        primitives: this.primitives,
        nodeBounds: new Float32Array(0),
        nodeMeta: new Int32Array(0),
        order,
        rootNode: -1,
      };
    }

    const maxNodes = Math.max(1, n * 2);
    const nodeBounds = new Float32Array(maxNodes * 6);
    const nodeMeta = new Int32Array(maxNodes * 3);
    let nodeCount = 0;
    const aabb = this.enuAabb;

    const stackStart = new Int32Array(256);
    const stackEnd = new Int32Array(256);
    const stackNode = new Int32Array(256);
    let sp = 0;

    const rootNode = nodeCount++;
    stackStart[sp] = 0;
    stackEnd[sp] = n;
    stackNode[sp] = rootNode;
    sp += 1;

    while (sp > 0) {
      sp -= 1;
      const start = stackStart[sp];
      const end = stackEnd[sp];
      const nodeIdx = stackNode[sp];

      let minX = Infinity, minY = Infinity, minZ = Infinity;
      let maxX = -Infinity, maxY = -Infinity, maxZ = -Infinity;
      let cMinX = Infinity, cMinY = Infinity, cMinZ = Infinity;
      let cMaxX = -Infinity, cMaxY = -Infinity, cMaxZ = -Infinity;

      for (let i = start; i < end; i += 1) {
        const b = order[i] * 6;
        const x0 = aabb[b], y0 = aabb[b + 1], z0 = aabb[b + 2];
        const x1 = aabb[b + 3], y1 = aabb[b + 4], z1 = aabb[b + 5];
        if (x0 < minX) minX = x0; if (y0 < minY) minY = y0; if (z0 < minZ) minZ = z0;
        if (x1 > maxX) maxX = x1; if (y1 > maxY) maxY = y1; if (z1 > maxZ) maxZ = z1;
        const cx = 0.5 * (x0 + x1), cy = 0.5 * (y0 + y1), cz = 0.5 * (z0 + z1);
        if (cx < cMinX) cMinX = cx; if (cx > cMaxX) cMaxX = cx;
        if (cy < cMinY) cMinY = cy; if (cy > cMaxY) cMaxY = cy;
        if (cz < cMinZ) cMinZ = cz; if (cz > cMaxZ) cMaxZ = cz;
      }

      const nb = nodeIdx * 6;
      nodeBounds[nb] = minX; nodeBounds[nb + 1] = minY; nodeBounds[nb + 2] = minZ;
      nodeBounds[nb + 3] = maxX; nodeBounds[nb + 4] = maxY; nodeBounds[nb + 5] = maxZ;

      const count = end - start;
      if (count <= 16) {
        const nm = nodeIdx * 3;
        nodeMeta[nm] = start;
        nodeMeta[nm + 1] = count;
        nodeMeta[nm + 2] = 1;
        continue;
      }

      const spanX = cMaxX - cMinX;
      const spanY = cMaxY - cMinY;
      const spanZ = cMaxZ - cMinZ;
      const axis = spanX >= spanY && spanX >= spanZ ? 0 : spanY >= spanZ ? 1 : 2;
      const mid =
        axis === 0 ? 0.5 * (cMinX + cMaxX) : axis === 1 ? 0.5 * (cMinY + cMaxY) : 0.5 * (cMinZ + cMaxZ);

      let left = start;
      let right = end - 1;
      while (left <= right) {
        const b = order[left] * 6;
        const c = 0.5 * (aabb[b + axis] + aabb[b + 3 + axis]);
        if (c < mid) {
          left += 1;
        } else {
          const tmp = order[left];
          order[left] = order[right];
          order[right] = tmp;
          right -= 1;
        }
      }
      if (left <= start || left >= end) {
        left = start + (count >> 1);
      }

      const leftNode = nodeCount++;
      const rightNode = nodeCount++;
      const nm = nodeIdx * 3;
      nodeMeta[nm] = leftNode;
      nodeMeta[nm + 1] = rightNode;
      nodeMeta[nm + 2] = 0;

      if (sp + 2 <= stackStart.length) {
        stackStart[sp] = left;
        stackEnd[sp] = end;
        stackNode[sp] = rightNode;
        sp += 1;
        stackStart[sp] = start;
        stackEnd[sp] = left;
        stackNode[sp] = leftNode;
        sp += 1;
      }
    }

    return {
      enuInv0: enuInv[0], enuInv1: enuInv[1], enuInv2: enuInv[2],
      enuInv4: enuInv[4], enuInv5: enuInv[5], enuInv6: enuInv[6],
      enuInv8: enuInv[8], enuInv9: enuInv[9], enuInv10: enuInv[10],
      enuInv12: enuInv[12], enuInv13: enuInv[13], enuInv14: enuInv[14],
      count: n,
      enuAabb: this.enuAabb.subarray(0, n * 6),
      invAffine: this.invAffine.subarray(0, n * 12),
      unitExtents: this.unitExtents.subarray(0, n * 6),
      payloads: this.payloads,
      primitiveIndices: this.primitiveIndices.subarray(0, n),
      primitives: this.primitives,
      nodeBounds: nodeBounds.subarray(0, nodeCount * 6),
      nodeMeta: nodeMeta.subarray(0, nodeCount * 3),
      order,
      rootNode,
    };
  }
}

function intersectRayAabb(
  ox: number, oy: number, oz: number,
  invDx: number, invDy: number, invDz: number,
  minX: number, minY: number, minZ: number,
  maxX: number, maxY: number, maxZ: number,
  maxT: number,
): number {
  const tx1 = (minX - ox) * invDx;
  const tx2 = (maxX - ox) * invDx;
  let tmin = tx1 < tx2 ? tx1 : tx2;
  let tmax = tx1 > tx2 ? tx1 : tx2;

  const ty1 = (minY - oy) * invDy;
  const ty2 = (maxY - oy) * invDy;
  const tyMin = ty1 < ty2 ? ty1 : ty2;
  const tyMax = ty1 > ty2 ? ty1 : ty2;
  if (tyMin > tmin) tmin = tyMin;
  if (tyMax < tmax) tmax = tyMax;
  if (tmax < tmin || tmax < 0 || tmin > maxT) return Infinity;

  const tz1 = (minZ - oz) * invDz;
  const tz2 = (maxZ - oz) * invDz;
  const tzMin = tz1 < tz2 ? tz1 : tz2;
  const tzMax = tz1 > tz2 ? tz1 : tz2;
  if (tzMin > tmin) tmin = tzMin;
  if (tzMax < tmax) tmax = tzMax;
  if (tmax < tmin || tmax < 0 || tmin > maxT) return Infinity;
  return tmin >= 0 ? tmin : 0;
}

const RAY_STACK_NODES = new Int32Array(256);

export function pickSandboxRay(
  _Cesium: typeof CesiumTypes,
  ray: { origin: { x: number; y: number; z: number }; direction: { x: number; y: number; z: number } },
  index: SandboxPickIndex,
  isVisible?: (componentId: string) => boolean,
): SandboxPickHit | null {
  if (!index || index.count === 0 || index.rootNode < 0) return null;
  const rox = ray.origin.x, roy = ray.origin.y, roz = ray.origin.z;
  const rdx = ray.direction.x, rdy = ray.direction.y, rdz = ray.direction.z;

  const ox = index.enuInv0 * rox + index.enuInv4 * roy + index.enuInv8 * roz + index.enuInv12;
  const oy = index.enuInv1 * rox + index.enuInv5 * roy + index.enuInv9 * roz + index.enuInv13;
  const oz = index.enuInv2 * rox + index.enuInv6 * roy + index.enuInv10 * roz + index.enuInv14;
  const dx = index.enuInv0 * rdx + index.enuInv4 * rdy + index.enuInv8 * rdz;
  const dy = index.enuInv1 * rdx + index.enuInv5 * rdy + index.enuInv9 * rdz;
  const dz = index.enuInv2 * rdx + index.enuInv6 * rdy + index.enuInv10 * rdz;

  const invDx = Math.abs(dx) > 1e-12 ? 1 / dx : (dx >= 0 ? 1e12 : -1e12);
  const invDy = Math.abs(dy) > 1e-12 ? 1 / dy : (dy >= 0 ? 1e12 : -1e12);
  const invDz = Math.abs(dz) > 1e-12 ? 1 / dz : (dz >= 0 ? 1e12 : -1e12);

  const { nodeBounds, nodeMeta, enuAabb, invAffine, unitExtents, order, payloads } = index;
  let bestT = Infinity;
  let bestIdx = -1;

  const rootOff = index.rootNode * 6;
  if (
    intersectRayAabb(
      ox, oy, oz, invDx, invDy, invDz,
      nodeBounds[rootOff], nodeBounds[rootOff + 1], nodeBounds[rootOff + 2],
      nodeBounds[rootOff + 3], nodeBounds[rootOff + 4], nodeBounds[rootOff + 5],
      bestT,
    ) === Infinity
  ) {
    return null;
  }

  let sp = 0;
  RAY_STACK_NODES[sp++] = index.rootNode;

  while (sp > 0) {
    const nodeIdx = RAY_STACK_NODES[--sp];
    const nm = nodeIdx * 3;
    if (nodeMeta[nm + 2] === 1) {
      const start = nodeMeta[nm];
      const end = start + nodeMeta[nm + 1];
      for (let i = start; i < end; i += 1) {
        const entry = order[i];
        const a6 = entry * 6;
        if (
          intersectRayAabb(
            ox, oy, oz, invDx, invDy, invDz,
            enuAabb[a6], enuAabb[a6 + 1], enuAabb[a6 + 2],
            enuAabb[a6 + 3], enuAabb[a6 + 4], enuAabb[a6 + 5],
            bestT,
          ) === Infinity
        ) {
          continue;
        }
        const payload = payloads[entry];
        if (isVisible && !isVisible(payload.editableComponentId)) continue;

        const m = entry * 12;
        const lox = invAffine[m] * ox + invAffine[m + 1] * oy + invAffine[m + 2] * oz + invAffine[m + 3];
        const loy = invAffine[m + 4] * ox + invAffine[m + 5] * oy + invAffine[m + 6] * oz + invAffine[m + 7];
        const loz = invAffine[m + 8] * ox + invAffine[m + 9] * oy + invAffine[m + 10] * oz + invAffine[m + 11];
        const ldx = invAffine[m] * dx + invAffine[m + 1] * dy + invAffine[m + 2] * dz;
        const ldy = invAffine[m + 4] * dx + invAffine[m + 5] * dy + invAffine[m + 6] * dz;
        const ldz = invAffine[m + 8] * dx + invAffine[m + 9] * dy + invAffine[m + 10] * dz;

        const invLdx = Math.abs(ldx) > 1e-12 ? 1 / ldx : (ldx >= 0 ? 1e12 : -1e12);
        const invLdy = Math.abs(ldy) > 1e-12 ? 1 / ldy : (ldy >= 0 ? 1e12 : -1e12);
        const invLdz = Math.abs(ldz) > 1e-12 ? 1 / ldz : (ldz >= 0 ? 1e12 : -1e12);

        const tHit = intersectRayAabb(
          lox, loy, loz, invLdx, invLdy, invLdz,
          unitExtents[a6], unitExtents[a6 + 1], unitExtents[a6 + 2],
          unitExtents[a6 + 3], unitExtents[a6 + 4], unitExtents[a6 + 5],
          bestT,
        );
        if (tHit < bestT) {
          bestT = tHit;
          bestIdx = entry;
        }
      }
      continue;
    }

    const leftNode = nodeMeta[nm];
    const rightNode = nodeMeta[nm + 1];
    const lo = leftNode * 6;
    const ro = rightNode * 6;
    const tLeft = intersectRayAabb(
      ox, oy, oz, invDx, invDy, invDz,
      nodeBounds[lo], nodeBounds[lo + 1], nodeBounds[lo + 2],
      nodeBounds[lo + 3], nodeBounds[lo + 4], nodeBounds[lo + 5],
      bestT,
    );
    const tRight = intersectRayAabb(
      ox, oy, oz, invDx, invDy, invDz,
      nodeBounds[ro], nodeBounds[ro + 1], nodeBounds[ro + 2],
      nodeBounds[ro + 3], nodeBounds[ro + 4], nodeBounds[ro + 5],
      bestT,
    );

    if (tLeft < Infinity && tRight < Infinity) {
      if (sp + 2 <= RAY_STACK_NODES.length) {
        if (tLeft <= tRight) {
          RAY_STACK_NODES[sp++] = rightNode;
          RAY_STACK_NODES[sp++] = leftNode;
        } else {
          RAY_STACK_NODES[sp++] = leftNode;
          RAY_STACK_NODES[sp++] = rightNode;
        }
      }
    } else if (tLeft < Infinity && sp < RAY_STACK_NODES.length) {
      RAY_STACK_NODES[sp++] = leftNode;
    } else if (tRight < Infinity && sp < RAY_STACK_NODES.length) {
      RAY_STACK_NODES[sp++] = rightNode;
    }
  }

  if (bestIdx < 0) return null;
  const primIdx = index.primitiveIndices[bestIdx];
  return {
    payload: payloads[bestIdx],
    primitive: primIdx >= 0 ? (index.primitives[primIdx] ?? null) : null,
    distanceM: bestT,
  };
}

export function extractCesiumPickPayload(
  pickedId: unknown,
  currentTime?: CesiumTypes.JulianDate,
  pickMetadataMap?: Map<string, CesiumPickPayload>,
): CesiumPickPayload | null {
  if (typeof pickedId === "string") {
    return pickMetadataMap?.get(pickedId) ?? null;
  }
  if (!pickedId || typeof pickedId !== "object") return null;
  const candidate = pickedId as Partial<CesiumPickPayload> & {
    id?: string;
    properties?: { getValue?: (t?: CesiumTypes.JulianDate) => Record<string, unknown> | undefined };
  };
  if (typeof candidate.editableComponentId === "string" && typeof candidate.occurrenceId === "string") {
    return candidate as CesiumPickPayload;
  }
  const props = candidate.properties?.getValue?.(currentTime) ?? undefined;
  if (props && typeof props.editableComponentId === "string") {
    const compId = String(props.editableComponentId);
    return {
      entity: pickedId as CesiumTypes.Entity,
      editableComponentId: compId,
      occurrenceId: typeof props.occurrenceId === "string" ? props.occurrenceId : compId,
      patternId: typeof props.patternId === "string" ? props.patternId : null,
      typeId: typeof props.typeId === "string" ? props.typeId : null,
      zoneId: typeof props.zoneId === "string" ? props.zoneId : null,
      assemblyId: typeof props.assemblyId === "string" ? props.assemblyId : null,
      hostComponentId: typeof props.hostComponentId === "string" ? props.hostComponentId : null,
    };
  }
  return null;
}

function componentInstanceSignature(component: EditableModelComponent): string | null {
  const freeformSig = freeformGeometrySignature(component, "detailed");
  if (freeformSig) {
    return `${freeformSig}|${component.material_family || "concrete"}`;
  }
  const typeId =
    component.type_id ??
    (typeof component.metadata?.type_id === "string" ? component.metadata.type_id : null);
  if (typeId) {
    const color = (component.material?.color || "#475569").toLowerCase();
    return `type|${typeId}|${color}|${component.material_family || "steel"}`;
  }
  if (component.universal) return nativeKey(component, "detailed") + "|" + component.material_family;
  const twSig = tempWorksGeometrySignature(component, "detailed");
  if (twSig) {
    return `${twSig}|${component.material_family || "steel"}`;
  }
  const siSig = specialInfraGeometrySignature(component, "detailed");
  if (siSig) {
    return `${siSig}|${component.material_family || "concrete"}`;
  }
  const trSig = transportGeometrySignature(component, "detailed");
  if (trSig) {
    return `${trSig}|${component.material_family || "concrete"}`;
  }
  const mepSig = mepGeometrySignature(component, "detailed");
  if (mepSig) {
    return `${mepSig}|${component.material_family || "steel"}`;
  }
  const archSig = archGeometrySignature(component, "detailed");
  if (archSig) {
    return `${archSig}|${component.material_family || "glazing"}`;
  }
  const strSig = structuralGeometrySignature(component, "detailed");
  if (strSig) {
    return `${strSig}|${component.material_family || "steel"}`;
  }
  const geoSig = geotechGeometrySignature(component, "detailed");
  if (geoSig) {
    return `${geoSig}|${component.material_family || "concrete"}`;
  }
  const detSig = detailingGeometrySignature(component, "detailed");
  if (detSig) {
    return `${detSig}|${component.material_family || "rebar"}`;
  }
  const hwSig = hardwareGeometrySignature(component, "detailed");
  if (hwSig) {
    return `${hwSig}|${component.material_family || "steel"}`;
  }
  if (
    Array.isArray(component.metadata?.batched_segments) ||
    Array.isArray(component.metadata?.segments)
  ) {
    return null;
  }
  const g = component.geometry;
  const layerGroup = component.layer_group || component.category;
  const mat = component.material_family || "concrete";
  if (g.kind === "box") {
    const sx = g.size[0], sy = g.size[1], sz = g.height_m ?? g.size[2];
    return `${layerGroup}|box|${sx.toFixed(3)}x${sy.toFixed(3)}x${sz.toFixed(3)}|${mat}`;
  }
  if (g.kind === "cylinder" || g.kind === "sweep") {
    const dx = g.end[0] - g.start[0], dy = g.end[1] - g.start[1], dz = g.end[2] - g.start[2];
    const len = Math.sqrt(dx * dx + dy * dy + dz * dz);
    return `${layerGroup}|cyl|${len.toFixed(3)}x${g.radius_m.toFixed(3)}|${mat}`;
  }
  return null;
}

function buildLocalCesiumGeometry(
  Cesium: typeof CesiumTypes,
  mesh: THREE.Mesh<THREE.BufferGeometry>,
) {
  const sourcePositions = mesh.geometry.getAttribute("position");
  const sourceNormals = mesh.geometry.getAttribute("normal");
  const positions = new Float64Array(sourcePositions.count * 3);
  const normals = new Float32Array(sourceNormals.count * 3);
  const surfacePositions = new Float32Array(sourcePositions.count * 3);
  for (let i = 0; i < sourcePositions.count; i++) {
    const x = sourcePositions.getX(i);
    const y = sourcePositions.getY(i);
    const z = sourcePositions.getZ(i);
    positions.set([x, y, z], i * 3);
    surfacePositions.set([x, y, z], i * 3);
    normals.set([sourceNormals.getX(i), sourceNormals.getY(i), sourceNormals.getZ(i)], i * 3);
  }
  const sphere = Cesium.BoundingSphere.fromVertices(positions);
  return new Cesium.Geometry({
    attributes: Object.assign(new Cesium.GeometryAttributes(), {
      position: new Cesium.GeometryAttribute({ componentDatatype: Cesium.ComponentDatatype.DOUBLE, componentsPerAttribute: 3, values: positions }),
      surfacePosition: new Cesium.GeometryAttribute({ componentDatatype: Cesium.ComponentDatatype.FLOAT, componentsPerAttribute: 3, values: surfacePositions }),
      normal: new Cesium.GeometryAttribute({ componentDatatype: Cesium.ComponentDatatype.FLOAT, componentsPerAttribute: 3, values: normals }),
    }),
    indices: new Uint32Array(mesh.geometry.index?.array ?? Array.from({ length: sourcePositions.count }, (_, i) => i)),
    primitiveType: Cesium.PrimitiveType.TRIANGLES,
    boundingSphere: sphere,
  });
}

function toCesiumMatrix4Into(m: THREE.Matrix4, out: CesiumTypes.Matrix4) {
  const e = m.elements;
  const arr = out as unknown as number[];
  for (let i = 0; i < 16; i += 1) {
    arr[i] = e[i];
  }
  return out;
}

function toCesiumMatrix4(Cesium: typeof CesiumTypes, m: THREE.Matrix4) {
  const e = m.elements;
  return new Cesium.Matrix4(
    e[0], e[4], e[8], e[12],
    e[1], e[5], e[9], e[13],
    e[2], e[6], e[10], e[14],
    e[3], e[7], e[11], e[15],
  );
}

/** Single-draw-call instanced contextual site trees along road/bridge embankments. */
export function buildInstancedSiteTrees(
  Cesium: typeof CesiumTypes,
  originLng: number,
  originLat: number,
  elevationM: number,
  radiusM = 55,
  count = 16,
) {
  const enu = Cesium.Transforms.eastNorthUpToFixedFrame(
    Cesium.Cartesian3.fromDegrees(originLng, originLat, elevationM),
  );
  const cone = new THREE.ConeGeometry(2.2, 6.5, 8);
  cone.rotateX(Math.PI / 2);
  cone.translate(0, 0, 5.2);
  const dummyMesh = new THREE.Mesh(cone);
  const unitGeometry = buildLocalCesiumGeometry(Cesium, dummyMesh);
  cone.dispose();

  const instances: CesiumTypes.GeometryInstance[] = [];
  for (let i = 0; i < count; i++) {
    const angle = (i / count) * Math.PI * 2;
    const dist = radiusM + (i % 3) * 6;
    const lx = Math.cos(angle) * dist;
    const ly = Math.sin(angle) * dist;
    const scale = 0.85 + (i % 4) * 0.12;
    const localMat = new THREE.Matrix4().makeTranslation(lx, ly, 0).scale(new THREE.Vector3(scale, scale, scale));
    const worldMat = Cesium.Matrix4.multiply(enu, toCesiumMatrix4(Cesium, localMat), new Cesium.Matrix4());
    const shade = Cesium.Color.fromCssColorString(i % 2 === 0 ? "#2d6a4f" : "#40916c");
    instances.push(
      new Cesium.GeometryInstance({
        geometry: unitGeometry,
        modelMatrix: worldMat,
        attributes: { color: Cesium.ColorGeometryInstanceAttribute.fromColor(shade) },
      }),
    );
  }

  return new Cesium.Primitive({
    geometryInstances: instances,
    appearance: createComponentShaderAppearance(Cesium, false, false, false),
    shadows: Cesium.ShadowMode.ENABLED,
    asynchronous: false,
  });
}

/** Use the same primitive meshes as the grid, including tilted/scaled cylinders. */
export function buildSandboxMapPrimitives(
  Cesium: typeof CesiumTypes,
  entities: CesiumTypes.EntityCollection,
  doc: EditableModelDocument,
  selected: string[],
  ground: number,
  clip?: AnalysisClip,
  ghost = false,
  displayOpacity: Record<string, number> = {},
  xrayMode: XrayMode = "off",
  sim4dPhase: number | null = null,
) {
  const enu = Cesium.Transforms.eastNorthUpToFixedFrame(Cesium.Cartesian3.fromDegrees(doc.origin.lng, doc.origin.lat, ground + doc.origin.elevation_m));
  const heading = new THREE.Matrix4().makeRotationZ(THREE.MathUtils.degToRad(doc.origin.heading_deg));
  const collection = new Cesium.PrimitiveCollection();
  const spheres: CesiumTypes.BoundingSphere[] = [];

  const storeState = useProjectStore.getState();
  const clashFocus = !ghost ? storeState.activeClashFocus : null;
  const expandedDocComponents = expandOccurrencePatterns(doc);
  let renderComponents = expandedDocComponents;
  if (!ghost && storeState.federatedComponents.length > 0) {
    const docIds = new Set(expandedDocComponents.map((dc) => dc.id));
    renderComponents = [
      ...expandedDocComponents,
      ...storeState.federatedComponents.filter((fc) => !docIds.has(fc.id)),
    ];
  }

  const boundsCenter = ((): [number, number, number] => {
    let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity, minZ = Infinity, maxZ = -Infinity;
    for (const c of renderComponents) {
      const [px, py, pz] = c.transform.position;
      if (c.geometry.kind === "cylinder" || c.geometry.kind === "sweep") {
        const [sx, sy, sz] = c.geometry.start;
        const [ex, ey, ez] = c.geometry.end;
        minX = Math.min(minX, sx, ex); maxX = Math.max(maxX, sx, ex);
        minY = Math.min(minY, sy, ey); maxY = Math.max(maxY, sy, ey);
        minZ = Math.min(minZ, sz, ez); maxZ = Math.max(maxZ, sz, ez);
      } else if (c.geometry.kind === "box" || c.geometry.kind === "extrusion") {
        const [sx, sy, sz] = c.geometry.size ?? [1, 1, 1];
        minX = Math.min(minX, px - (sx * c.transform.scale[0]) / 2);
        maxX = Math.max(maxX, px + (sx * c.transform.scale[0]) / 2);
        minY = Math.min(minY, py - (sy * c.transform.scale[1]) / 2);
        maxY = Math.max(maxY, py + (sy * c.transform.scale[1]) / 2);
        minZ = Math.min(minZ, pz - (sz * c.transform.scale[2]) / 2);
        maxZ = Math.max(maxZ, pz + (sz * c.transform.scale[2]) / 2);
      } else {
        const w = (c.universal?.geometry?.width_mm ?? 1000) / 1000;
        const l = (c.universal?.geometry?.length_mm ?? c.universal?.geometry?.width_mm ?? 1000) / 1000;
        const h = (c.universal?.geometry?.height_mm ?? 1000) / 1000;
        minX = Math.min(minX, px - (w * c.transform.scale[0]) / 2);
        maxX = Math.max(maxX, px + (w * c.transform.scale[0]) / 2);
        minY = Math.min(minY, py - (l * c.transform.scale[1]) / 2);
        maxY = Math.max(maxY, py + (l * c.transform.scale[1]) / 2);
        minZ = Math.min(minZ, pz - (h * c.transform.scale[2]) / 2);
        maxZ = Math.max(maxZ, pz + (h * c.transform.scale[2]) / 2);
      }
    }
    if (!Number.isFinite(minX)) return [0, 0, 0];
    return [0.5 * (minX + maxX), 0.5 * (minY + maxY), 0.5 * (minZ + maxZ)];
  })();

  const planes = clip ? clipPlanes(clip, boundsCenter) : [];
  if (!ghost) {
    const sLine = storeState.sectionClipLine;
    if (sLine?.active) {
      const n = new THREE.Vector3(sLine.nxEnu, sLine.nyEnu, 0);
      if (n.lengthSq() > 1e-12) {
        planes.push(
          new THREE.Plane().setFromNormalAndCoplanarPoint(
            n.normalize(),
            new THREE.Vector3(sLine.pxEnu, sLine.pyEnu, 0),
          ),
        );
      }
    }
    for (const sec of storeState.namedSectionPlanes ?? []) {
      if (!sec.active) continue;
      const sign = sec.flipped ? -1 : 1;
      const n = new THREE.Vector3(sec.nxEnu * sign, sec.nyEnu * sign, sec.nzEnu * sign);
      if (n.lengthSq() > 1e-12) {
        planes.push(
          new THREE.Plane().setFromNormalAndCoplanarPoint(
            n.normalize(),
            new THREE.Vector3(sec.pxEnu, sec.pyEnu, sec.pzEnu),
          ),
        );
      }
    }
  }

  // Identify repeated identical-geometry groups (count >= 4, or >= 2 for universal) for single-draw-call GPU instancing
  const detailMode = storeState.renderResolution === "simplified" ? "simplified" : "detailed";
  const signatureCounts = new Map<string, number>();
  if (!ghost && planes.length === 0) {
    for (const component of renderComponents) {
      if (
        !isComponentDisplayVisible(component, storeState.componentVisibilityOverrides, storeState.hiddenComponentIds) ||
        !isComponentVisibleInUnifiedLayers(component, storeState.scene3dLayers) ||
        component.geometry.kind === "asset_instance"
      ) continue;
      const tierIndex = ENGINEERING_TIER_ORDER.indexOf(classifyComponentTier(component)) + 1;
      if (typeof sim4dPhase === "number" && tierIndex > sim4dPhase) continue;
      const sig = componentInstanceSignature(component);
      if (sig) signatureCounts.set(sig, (signatureCounts.get(sig) ?? 0) + 1);
    }
  }

  type MergedChunkBuffer = {
    unitPos: Float32Array;
    unitNorm: Float32Array;
    unitIdx: Uint32Array;
    unitVCount: number;
    unitICount: number;
    localMats: Float64Array;
    rgbaBytes: Uint8Array;
    count: number;
    capacity: number;
  };
  type InstancedGroupBucket = {
    unitGeometry: CesiumTypes.Geometry | null;
    instances: CesiumTypes.GeometryInstance[];
    merged: MergedChunkBuffer | null;
    visualMetal: boolean;
    visualGlazed: boolean;
    translucent: boolean;
    primitiveIndex: number;
    unitMeshMatrix: THREE.Matrix4;
    hasUnitMeshMatrix: boolean;
    unitCenter: THREE.Vector3;
    unitRadius: number;
    unitExtents: [number, number, number, number, number, number];
    geometryIncludesScale: boolean;
    geomStartEndKey: string | null;
    hasBulkBounds: boolean;
    bulkMinX: number;
    bulkMinY: number;
    bulkMinZ: number;
    bulkMaxX: number;
    bulkMaxY: number;
    bulkMaxZ: number;
  };
  const instancedBuckets = new Map<string, InstancedGroupBucket>();
  const pickMetadataMap = new Map<string, CesiumPickPayload>();
  const pickBuilder = !ghost ? new SandboxPickBuilder() : null;

  const scratchPos = new THREE.Vector3();
  const scratchEuler = new THREE.Euler();
  const scratchQuat = new THREE.Quaternion();
  const scratchScale = new THREE.Vector3();
  const scratchGroupMat = new THREE.Matrix4();
  const scratchLocalMat = new THREE.Matrix4();
  const scratchCenterVec = new THREE.Vector3();
  const scratchCesiumMat = new Cesium.Matrix4();
  const identityMat4 = new THREE.Matrix4();

  const safeCssColor = (raw: unknown, fallback = "#64748b") => {
    const candidate = typeof raw === "string" && raw.trim().length > 0 ? raw.trim() : fallback;
    try {
      return Cesium.Color.fromCssColorString(candidate) ?? Cesium.Color.fromCssColorString(fallback);
    } catch {
      return Cesium.Color.fromCssColorString(fallback);
    }
  };

  for (const component of renderComponents) {
    if (
      !isComponentDisplayVisible(component, storeState.componentVisibilityOverrides, storeState.hiddenComponentIds) ||
      !isComponentVisibleInUnifiedLayers(component, storeState.scene3dLayers) ||
      component.geometry?.kind === "asset_instance"
    ) continue;
    let object: THREE.Group | null = null;
    try {
    const tierIndex = ENGINEERING_TIER_ORDER.indexOf(classifyComponentTier(component)) + 1;
    if (typeof sim4dPhase === "number" && tierIndex > sim4dPhase) continue;
    const isActive4dFront = typeof sim4dPhase === "number" && tierIndex === sim4dPhase;
    const finish = displayMaterial(component);
    const catLower = (component.category || "").toLowerCase();
    const visualMetal =
      /Steel|Connection|Stair|zinc/i.test(finish.finish) ||
      /truss|cable|steel|bearing|railing|lighting|gusset|base_plate|bolt|fastener|shear_stud|cladding|roofing/.test(catLower) ||
      Boolean(component.metadata?.steel_profile);
    const visualGlazed = /glaz|curtain|glass|skylight|window/.test(catLower) || component.material_family === "glass" || /glazing/i.test(finish.finish);
    const isClashA =
      !!clashFocus &&
      (component.id === clashFocus.componentAId || component.name === clashFocus.componentAId);
    const isClashB =
      !!clashFocus &&
      !isClashA &&
      (component.id === clashFocus.componentBId || component.name === clashFocus.componentBId);
    const heatmapActive = (storeState.utilizationHeatmapEnabled || storeState.heatmapMode) && !clashFocus;
    const resolvedDcr = heatmapActive
      ? resolveComponentDcr(component, storeState.componentUtilizations)
      : null;
    const baseHex = ghost
      ? "#8ca79f"
      : isClashA
        ? "#EF4444"
        : isClashB
          ? "#F59E0B"
          : resolvedDcr !== null
            ? (storeState.utilizationHeatmapEnabled
                ? dcrHeatmapHex(resolvedDcr)
                : utilizationHeatmapHex(resolvedDcr))
            : component.metadata?.source === "assistant_supervised_primitive"
              ? "#E879F9"
              : finish.color;
    const base = safeCssColor(baseHex, "#64748b");
    const baseDisplayAlpha = resolveComponentDisplayAlpha(component, ghost, xrayMode, displayOpacity, storeState.groundOpacity);
    const materialOpacity = !ghost && !clashFocus && !heatmapActive && typeof finish.opacity === "number" && finish.opacity > 0 && finish.opacity < 1
      ? finish.opacity
      : 1.0;
    const rawAlpha = clashFocus
      ? isClashA || isClashB
        ? 1.0
        : 0.12
      : heatmapActive && resolvedDcr === null && (ENVELOPE_LAYERS.has(catLower) || component.structural_tier === "outer_envelope_finishes")
        ? 0.18
        : Math.min(baseDisplayAlpha, materialOpacity);
    const alpha = isActive4dFront && !clashFocus ? Math.min(rawAlpha, 0.92) : rawAlpha;
    const activeBase = isActive4dFront && !clashFocus
      ? Cesium.Color.lerp(base, safeCssColor("#f59e0b"), 0.28, new Cesium.Color())
      : base;
    const color = (selected.includes(component.id) && !ghost && !clashFocus ? Cesium.Color.lerp(activeBase, safeCssColor("#74b7dc"), 0.10, new Cesium.Color()) : activeBase).withAlpha(alpha);

    const sig = !ghost && planes.length === 0 && (!selected.includes(component.id) || Boolean(component.occurrence_id || component.type_id)) && !isClashA && !isClashB && resolvedDcr === null
      ? componentInstanceSignature(component)
      : null;
    const sigCount = sig ? (signatureCounts.get(sig) ?? 0) : 0;
    const minInstanceCount = component.universal || component.occurrence_id || component.type_id ? 2 : 4;
    const isInstancedCandidate = Boolean(sig && sigCount >= minInstanceCount);
    const isBulkHardware =
      isInstancedCandidate &&
      sigCount >= 32 &&
      (Boolean(component.pattern_id || component.occurrence_id) ||
        Boolean(component.universal?.identity?.catalog_id?.startsWith("hw.")) ||
        /bolt|fastener|nut|washer|anchor|rivet|screw|nail|stud|coupler/i.test(catLower));
    const isBulkOccurrence =
      isInstancedCandidate &&
      (Boolean(component.occurrence_id || component.pattern_id) || sigCount >= 32);

    if (isInstancedCandidate && sig) {
      const bucketKey = `${sig}|alpha:${alpha < 1 ? "t" : "o"}`;
      const startEndKey =
        component.geometry.kind === "cylinder" || component.geometry.kind === "sweep"
          ? `${component.geometry.start.join(",")}->${component.geometry.end.join(",")}`
          : null;
      let bucket = instancedBuckets.get(bucketKey);
      let canUseFastTransform =
        Boolean(bucket) &&
        (startEndKey === null || bucket!.geomStartEndKey === startEndKey);

      if (!bucket || !canUseFastTransform) {
        const useSimplifiedUnitMesh = isBulkHardware || (isBulkOccurrence && renderComponents.length > 2000);
        object = componentObject(component, { detail: useSimplifiedUnitMesh ? "simplified" : detailMode });
        object.updateMatrixWorld(true);
        const mesh = object.children[0] as THREE.Mesh<THREE.BufferGeometry>;
        if (!mesh || !mesh.geometry || !mesh.geometry.getAttribute("position")) {
          releaseComponentObject(object);
          object = null;
          continue;
        }
        if (!(mesh instanceof THREE.InstancedMesh)) {
          if (
            isBulkHardware &&
            (component.geometry.kind === "cylinder" || component.geometry.kind === "sweep")
          ) {
            const dx = component.geometry.end[0] - component.geometry.start[0];
            const dy = component.geometry.end[1] - component.geometry.start[1];
            const dz = component.geometry.end[2] - component.geometry.start[2];
            const cylLen = Math.max(0.002, Math.hypot(dx, dy, dz));
            const lowPoly = new THREE.CylinderGeometry(
              component.geometry.radius_m,
              component.geometry.radius_m,
              cylLen,
              6,
            );
            const prevGeom = mesh.geometry;
            mesh.geometry = lowPoly;
            if (!prevGeom.userData?.sharedHardware) prevGeom.dispose();
          }
          if (!bucket) {
            const useMergedChunks = isBulkOccurrence && sigCount > 256;
            const unitGeometry = useMergedChunks ? null : buildLocalCesiumGeometry(Cesium, mesh);
            const firstPosAttr = mesh.geometry.getAttribute("position");
            const firstNormAttr = mesh.geometry.getAttribute("normal");
            const firstIdxAttr = mesh.geometry.index;
            let uMinX = Infinity, uMinY = Infinity, uMinZ = Infinity;
            let uMaxX = -Infinity, uMaxY = -Infinity, uMaxZ = -Infinity;
            let merged: MergedChunkBuffer | null = null;
            if (firstPosAttr && firstPosAttr.count > 0) {
              const vCount = firstPosAttr.count;
              const uPos = useMergedChunks ? new Float32Array(vCount * 3) : null;
              const uNorm = useMergedChunks ? new Float32Array(vCount * 3) : null;
              for (let i = 0; i < vCount; i += 1) {
                const vx = firstPosAttr.getX(i), vy = firstPosAttr.getY(i), vz = firstPosAttr.getZ(i);
                if (vx < uMinX) uMinX = vx; if (vx > uMaxX) uMaxX = vx;
                if (vy < uMinY) uMinY = vy; if (vy > uMaxY) uMaxY = vy;
                if (vz < uMinZ) uMinZ = vz; if (vz > uMaxZ) uMaxZ = vz;
                if (uPos && uNorm) {
                  const base = i * 3;
                  uPos[base] = vx; uPos[base + 1] = vy; uPos[base + 2] = vz;
                  if (firstNormAttr) {
                    uNorm[base] = firstNormAttr.getX(i);
                    uNorm[base + 1] = firstNormAttr.getY(i);
                    uNorm[base + 2] = firstNormAttr.getZ(i);
                  } else {
                    uNorm[base] = 0; uNorm[base + 1] = 0; uNorm[base + 2] = 1;
                  }
                }
              }
              if (useMergedChunks && uPos && uNorm) {
                const uIdx = firstIdxAttr
                  ? Uint32Array.from(firstIdxAttr.array)
                  : Uint32Array.from({ length: vCount }, (_, idx) => idx);
                const cap = Math.max(sigCount, 256);
                merged = {
                  unitPos: uPos,
                  unitNorm: uNorm,
                  unitIdx: uIdx,
                  unitVCount: vCount,
                  unitICount: uIdx.length,
                  localMats: new Float64Array(cap * 16),
                  rgbaBytes: new Uint8Array(cap * 4),
                  count: 0,
                  capacity: cap,
                };
              }
            } else {
              uMinX = -0.25; uMinY = -0.25; uMinZ = -0.25;
              uMaxX = 0.25; uMaxY = 0.25; uMaxZ = 0.25;
            }
            const uCx = 0.5 * (uMinX + uMaxX);
            const uCy = 0.5 * (uMinY + uMaxY);
            const uCz = 0.5 * (uMinZ + uMaxZ);
            const uRad = Math.max(
              component.universal ? 0.12 : 0.25,
              0.5 * Math.hypot(uMaxX - uMinX, uMaxY - uMinY, uMaxZ - uMinZ),
            );
            const usedNativeScale =
              object.scale.x === 1 &&
              object.scale.y === 1 &&
              object.scale.z === 1 &&
              (component.transform.scale[0] !== 1 ||
                component.transform.scale[1] !== 1 ||
                component.transform.scale[2] !== 1);
            const primitiveIndex = pickBuilder ? pickBuilder.primitives.length : -1;
            if (pickBuilder) pickBuilder.primitives.push(null);
            bucket = {
              unitGeometry,
              instances: [],
              merged,
              visualMetal,
              visualGlazed,
              translucent: alpha < 1,
              primitiveIndex,
              unitMeshMatrix: mesh.matrix.clone(),
              hasUnitMeshMatrix: !mesh.matrix.equals(identityMat4),
              unitCenter: new THREE.Vector3(uCx, uCy, uCz),
              unitRadius: uRad,
              unitExtents: [uMinX, uMinY, uMinZ, uMaxX, uMaxY, uMaxZ],
              geometryIncludesScale: usedNativeScale,
              geomStartEndKey: startEndKey,
              hasBulkBounds: false,
              bulkMinX: Infinity,
              bulkMinY: Infinity,
              bulkMinZ: Infinity,
              bulkMaxX: -Infinity,
              bulkMaxY: -Infinity,
              bulkMaxZ: -Infinity,
            };
            instancedBuckets.set(bucketKey, bucket);
            canUseFastTransform = true;
          }
        }
      }

      if (bucket && canUseFastTransform) {
        if (object) {
          releaseComponentObject(object);
          object = null;
        }
        scratchPos.fromArray(component.transform.position);
        scratchEuler.order = componentRotationOrder(component);
        scratchEuler.set(
          THREE.MathUtils.degToRad(component.transform.rotation_deg[0]),
          THREE.MathUtils.degToRad(component.transform.rotation_deg[1]),
          THREE.MathUtils.degToRad(component.transform.rotation_deg[2]),
        );
        scratchQuat.setFromEuler(scratchEuler);
        if (bucket.geometryIncludesScale) {
          scratchScale.set(1, 1, 1);
        } else {
          scratchScale.fromArray(component.transform.scale);
        }
        scratchGroupMat.compose(scratchPos, scratchQuat, scratchScale);
        scratchLocalMat.multiplyMatrices(heading, scratchGroupMat);
        if (bucket.hasUnitMeshMatrix) {
          scratchLocalMat.multiply(bucket.unitMeshMatrix);
        }

        const occId = component.occurrence_id ?? component.id;
        const patternId = component.pattern_id ?? (typeof component.metadata?.pattern_id === "string" ? component.metadata.pattern_id : null);
        const typeId = component.type_id ?? (typeof component.metadata?.type_id === "string" ? component.metadata.type_id : null);
        const zoneId = component.zone_id ?? (typeof component.metadata?.zone_id === "string" ? component.metadata.zone_id : null);
        const assemblyId = component.assembly_id ?? (typeof component.metadata?.assembly_id === "string" ? component.metadata.assembly_id : null);
        const hostComponentId = component.host_component_id ?? (typeof component.metadata?.host_component_id === "string" ? component.metadata.host_component_id : null);

        scratchCenterVec.copy(bucket.unitCenter).applyMatrix4(scratchLocalMat);
        const maxScale = Math.max(
          Math.abs(scratchScale.x),
          Math.abs(scratchScale.y),
          Math.abs(scratchScale.z),
        );
        const instRadius = Math.max(component.universal ? 0.12 : 0.25, bucket.unitRadius * maxScale);

        if (isBulkOccurrence) {
          bucket.hasBulkBounds = true;
          if (scratchCenterVec.x - instRadius < bucket.bulkMinX) bucket.bulkMinX = scratchCenterVec.x - instRadius;
          if (scratchCenterVec.x + instRadius > bucket.bulkMaxX) bucket.bulkMaxX = scratchCenterVec.x + instRadius;
          if (scratchCenterVec.y - instRadius < bucket.bulkMinY) bucket.bulkMinY = scratchCenterVec.y - instRadius;
          if (scratchCenterVec.y + instRadius > bucket.bulkMaxY) bucket.bulkMaxY = scratchCenterVec.y + instRadius;
          if (scratchCenterVec.z - instRadius < bucket.bulkMinZ) bucket.bulkMinZ = scratchCenterVec.z - instRadius;
          if (scratchCenterVec.z + instRadius > bucket.bulkMaxZ) bucket.bulkMaxZ = scratchCenterVec.z + instRadius;

          const currentIdx = bucket.merged ? bucket.merged.count : bucket.instances.length;
          const pickKey = pickMetadataMap.has(occId)
            ? `${occId}#${currentIdx}`
            : occId;
          const bulkPickPayload: CesiumPickPayload = {
            editableComponentId: component.id,
            occurrenceId: occId,
            patternId,
            typeId,
            zoneId,
            assemblyId,
            hostComponentId,
          };
          pickMetadataMap.set(pickKey, bulkPickPayload);
          if (pickBuilder) {
            const [uMinX, uMinY, uMinZ, uMaxX, uMaxY, uMaxZ] = bucket.unitExtents;
            pickBuilder.add(
              scratchLocalMat,
              uMinX, uMinY, uMinZ,
              uMaxX, uMaxY, uMaxZ,
              bulkPickPayload,
              bucket.primitiveIndex,
            );
          }
          if (bucket.merged) {
            const m = bucket.merged;
            if (m.count >= m.capacity) {
              const nextCap = m.capacity * 2;
              const nextMats = new Float64Array(nextCap * 16);
              nextMats.set(m.localMats);
              m.localMats = nextMats;
              const nextRgba = new Uint8Array(nextCap * 4);
              nextRgba.set(m.rgbaBytes);
              m.rgbaBytes = nextRgba;
              m.capacity = nextCap;
            }
            m.localMats.set(scratchLocalMat.elements, m.count * 16);
            const cOff = m.count * 4;
            m.rgbaBytes[cOff] = Math.max(0, Math.min(255, Math.round(color.red * 255)));
            m.rgbaBytes[cOff + 1] = Math.max(0, Math.min(255, Math.round(color.green * 255)));
            m.rgbaBytes[cOff + 2] = Math.max(0, Math.min(255, Math.round(color.blue * 255)));
            m.rgbaBytes[cOff + 3] = Math.max(0, Math.min(255, Math.round(color.alpha * 255)));
            m.count += 1;
            continue;
          }
          toCesiumMatrix4Into(scratchLocalMat, scratchCesiumMat);
          const modelMatrix = Cesium.Matrix4.multiply(enu, scratchCesiumMat, new Cesium.Matrix4());
          bucket.instances.push(
            new Cesium.GeometryInstance({
              geometry: bucket.unitGeometry!,
              modelMatrix,
              id: bulkPickPayload,
              attributes: { color: Cesium.ColorGeometryInstanceAttribute.fromColor(color) },
            }),
          );
          continue;
        }

        toCesiumMatrix4Into(scratchLocalMat, scratchCesiumMat);
        const modelMatrix = Cesium.Matrix4.multiply(enu, scratchCesiumMat, new Cesium.Matrix4());

        const worldCenter = Cesium.Matrix4.multiplyByPoint(
          enu,
          new Cesium.Cartesian3(scratchCenterVec.x, scratchCenterVec.y, scratchCenterVec.z),
          new Cesium.Cartesian3(),
        );
        const sphere = new Cesium.BoundingSphere(worldCenter, instRadius);
        spheres.push(sphere);
        const [uMinX, uMinY, uMinZ, uMaxX, uMaxY, uMaxZ] = bucket.unitExtents;
        const previewCorners = Array.from({ length: 8 }, (_, index) => {
          const lx = (index & 1) ? uMaxX : uMinX;
          const ly = (index & 2) ? uMaxY : uMinY;
          const lz = (index & 4) ? uMaxZ : uMinZ;
          const pLocal = new THREE.Vector3(lx, ly, lz).applyMatrix4(scratchLocalMat);
          const v = Cesium.Matrix4.multiplyByPoint(enu, new Cesium.Cartesian3(pLocal.x, pLocal.y, pLocal.z), new Cesium.Cartesian3());
          return [v.x, v.y, v.z];
        });
        const entity = entities.add({
          show: true,
          id: `editable:${component.id}`,
          name: componentDisplayName(component),
          position: sphere.center,
          properties: {
            editableComponentId: component.id,
            occurrenceId: occId,
            patternId,
            typeId,
            zoneId,
            assemblyId,
            hostComponentId,
            previewRadiusM: sphere.radius,
            previewCorners,
            structuralPresentation: /column|beam|slab|foundation|footing|stair|brac|brace|plate|connection/.test(componentRole(component)),
            layer: component.category,
            objectType: component.geometry.kind,
            instancedGroup: sig,
          },
        });
        const pickPayload: CesiumPickPayload = {
          entity,
          editableComponentId: component.id,
          occurrenceId: occId,
          patternId,
          typeId,
          zoneId,
          assemblyId,
          hostComponentId,
        };
        if (pickBuilder) {
          pickBuilder.add(
            scratchLocalMat,
            uMinX, uMinY, uMinZ,
            uMaxX, uMaxY, uMaxZ,
            pickPayload,
            bucket.primitiveIndex,
          );
        }
        bucket.instances.push(
          new Cesium.GeometryInstance({
            geometry: bucket.unitGeometry!,
            modelMatrix,
            id: pickPayload,
            attributes: { color: Cesium.ColorGeometryInstanceAttribute.fromColor(color) },
          }),
        );
        continue;
      }
    }

    if (!object) {
      object = componentObject(component, { detail: detailMode });
      object.updateMatrixWorld(true);
    }
    const mesh = object.children[0] as THREE.Mesh<THREE.BufferGeometry>;
    if (!mesh || !mesh.geometry || !mesh.geometry.getAttribute("position")) {
      releaseComponentObject(object);
      object = null;
      continue;
    }

    if (!ghost && planes.length === 0 && mesh instanceof THREE.InstancedMesh && mesh.count >= 2) {
      const unitGeometry = buildLocalCesiumGeometry(Cesium, mesh);
      const bucketKey = `subinst:${component.id}|alpha:${alpha < 1 ? "t" : "o"}`;
      let bucket = instancedBuckets.get(bucketKey);
      if (!bucket) {
        const primitiveIndex = pickBuilder ? pickBuilder.primitives.length : -1;
        if (pickBuilder) pickBuilder.primitives.push(null);
        bucket = {
          unitGeometry,
          instances: [],
          merged: null,
          visualMetal,
          visualGlazed,
          translucent: alpha < 1,
          primitiveIndex,
          unitMeshMatrix: identityMat4,
          hasUnitMeshMatrix: false,
          unitCenter: new THREE.Vector3(),
          unitRadius: 0.25,
          unitExtents: [-0.25, -0.25, -0.25, 0.25, 0.25, 0.25],
          geometryIncludesScale: false,
          geomStartEndKey: null,
          hasBulkBounds: false,
          bulkMinX: Infinity,
          bulkMinY: Infinity,
          bulkMinZ: Infinity,
          bulkMaxX: -Infinity,
          bulkMaxY: -Infinity,
          bulkMaxZ: -Infinity,
        };
        instancedBuckets.set(bucketKey, bucket);
      }
      const sourcePositions = mesh.geometry.getAttribute("position");
      const localExtents = [Infinity, Infinity, Infinity, -Infinity, -Infinity, -Infinity];
      const pt = new THREE.Vector3();
      const instMat = new THREE.Matrix4();
      const firstWorldMat = heading.clone().multiply(mesh.matrixWorld);
      let firstCenter = new Cesium.Cartesian3();
      for (let idx = 0; idx < mesh.count; idx++) {
        mesh.getMatrixAt(idx, instMat);
        const local = firstWorldMat.clone().multiply(instMat);
        const localCesiumMat = toCesiumMatrix4(Cesium, local);
        const modelMatrix = Cesium.Matrix4.multiply(enu, localCesiumMat, new Cesium.Matrix4());
        if (idx === 0) firstCenter = Cesium.Matrix4.getTranslation(modelMatrix, new Cesium.Cartesian3());
        for (let i = 0; i < sourcePositions.count; i++) {
          pt.fromBufferAttribute(sourcePositions, i).applyMatrix4(local);
          localExtents[0] = Math.min(localExtents[0], pt.x); localExtents[3] = Math.max(localExtents[3], pt.x);
          localExtents[1] = Math.min(localExtents[1], pt.y); localExtents[4] = Math.max(localExtents[4], pt.y);
          localExtents[2] = Math.min(localExtents[2], pt.z); localExtents[5] = Math.max(localExtents[5], pt.z);
        }
        bucket.instances.push(
          new Cesium.GeometryInstance({
            geometry: bucket.unitGeometry!,
            modelMatrix,
            id: `editable:${component.id}:inst:${idx}`,
            attributes: { color: Cesium.ColorGeometryInstanceAttribute.fromColor(color) },
          }),
        );
      }
      const previewCorners = Array.from({ length: 8 }, (_, index) => {
        const p = [0, 1, 2].map((a) => localExtents[a + ((index >> a) & 1) * 3]);
        const v = Cesium.Matrix4.multiplyByPoint(enu, new Cesium.Cartesian3(...(p as [number, number, number])), new Cesium.Cartesian3());
        return [v.x, v.y, v.z];
      });
      const radius = Math.max(0.12, Math.hypot(localExtents[3] - localExtents[0], localExtents[4] - localExtents[1], localExtents[5] - localExtents[2]) * 0.5);
      const sphere = new Cesium.BoundingSphere(firstCenter, radius);
      spheres.push(sphere);
      const entity = entities.add({
        show: true,
        id: `editable:${component.id}`,
        name: componentDisplayName(component),
        position: sphere.center,
        properties: {
          editableComponentId: component.id,
          occurrenceId: component.occurrence_id ?? component.id,
          patternId: component.pattern_id ?? null,
          typeId: component.type_id ?? null,
          zoneId: component.zone_id ?? null,
          assemblyId: component.assembly_id ?? null,
          hostComponentId: component.host_component_id ?? null,
          previewRadiusM: sphere.radius,
          previewCorners,
          structuralPresentation: false,
          layer: component.category,
          objectType: component.geometry.kind,
          instancedGroup: `subinst:${component.id}`,
        },
      });
      bucket.instances.forEach((gi, idx) => {
        const occId = component.occurrence_id ?? `${component.id}::inst::${idx}`;
        const payload: CesiumPickPayload = {
          entity,
          editableComponentId: component.id,
          occurrenceId: occId,
          patternId: component.pattern_id ?? null,
          typeId: component.type_id ?? (typeof component.metadata?.type_id === "string" ? component.metadata.type_id : null),
          zoneId: component.zone_id ?? (typeof component.metadata?.zone_id === "string" ? component.metadata.zone_id : null),
          assemblyId: component.assembly_id ?? (typeof component.metadata?.assembly_id === "string" ? component.metadata.assembly_id : null),
          hostComponentId: component.host_component_id ?? (typeof component.metadata?.host_component_id === "string" ? component.metadata.host_component_id : null),
        };
        gi.id = payload;
      });
      releaseComponentObject(object);
      continue;
    }

    let fullyClipped = false;
    if (planes.length) {
      const original = mesh.geometry;
      const clipped = clipGeometry(original,mesh.matrixWorld,planes);
      fullyClipped = clipped.getAttribute("position").count === 0;
      if (fullyClipped) clipped.dispose();
      else { mesh.geometry = clipped; if (!original.userData?.sharedHardware) original.dispose(); mesh.matrixWorld.identity(); }
    }
    const local = heading.clone().multiply(mesh.matrixWorld);
    const normalsMatrix = new THREE.Matrix3().getNormalMatrix(local);
    const sourcePositions = mesh.geometry.getAttribute("position");
    const sourceNormals = mesh.geometry.getAttribute("normal");
    const positions = new Float64Array(sourcePositions.count * 3);
    const normals = new Float32Array(sourceNormals.count * 3);
    const surfacePositions = new Float32Array(sourcePositions.count * 3);
    const point = new THREE.Vector3();
    const normal = new THREE.Vector3();
    for (let i = 0; i < sourcePositions.count; i++) {
      point.fromBufferAttribute(sourcePositions, i).applyMatrix4(local);
      surfacePositions.set([point.x,point.y,point.z],i*3);
      const world = Cesium.Matrix4.multiplyByPoint(enu, new Cesium.Cartesian3(point.x, point.y, point.z), new Cesium.Cartesian3());
      positions.set([world.x, world.y, world.z], i * 3);
      normal.fromBufferAttribute(sourceNormals, i).applyMatrix3(normalsMatrix).normalize();
      const worldNormal = Cesium.Matrix4.multiplyByPointAsVector(enu, new Cesium.Cartesian3(normal.x, normal.y, normal.z), new Cesium.Cartesian3());
      normals.set([worldNormal.x, worldNormal.y, worldNormal.z], i * 3);
    }
    const sphere = Cesium.BoundingSphere.fromVertices(positions);
    // Tight component bounds in ENU, not an expanded Earth-fixed axis-aligned box.
    const localExtents=[Infinity,Infinity,Infinity,-Infinity,-Infinity,-Infinity];
    for(let i=0;i<surfacePositions.length;i+=3)for(let a=0;a<3;a++){localExtents[a]=Math.min(localExtents[a],surfacePositions[i+a]);localExtents[a+3]=Math.max(localExtents[a+3],surfacePositions[i+a]);}
    const previewCorners=Array.from({length:8},(_,index)=>{const p=[0,1,2].map(a=>localExtents[a+((index>>a)&1)*3]);const v=Cesium.Matrix4.multiplyByPoint(enu,new Cesium.Cartesian3(...p as [number,number,number]),new Cesium.Cartesian3());return [v.x,v.y,v.z];});
    if (!fullyClipped) spheres.push(sphere);
    const entity = entities.add({
      show: !fullyClipped, id: `editable:${component.id}`, name: componentDisplayName(component), position: sphere.center,
      properties: { ...(ghost ? { referenceRevisionComponentId: component.id } : { editableComponentId: component.id }), previewRadiusM: sphere.radius, previewCorners, structuralPresentation: /column|beam|slab|foundation|footing|stair|brac|brace|plate|connection/.test(componentRole(component)), layer: component.category, objectType: component.geometry.kind },

    });
    const geometry = new Cesium.Geometry({
      attributes: Object.assign(new Cesium.GeometryAttributes(), {
        position: new Cesium.GeometryAttribute({ componentDatatype: Cesium.ComponentDatatype.DOUBLE, componentsPerAttribute: 3, values: positions }),
        surfacePosition: new Cesium.GeometryAttribute({componentDatatype:Cesium.ComponentDatatype.FLOAT,componentsPerAttribute:3,values:surfacePositions}),
        normal: new Cesium.GeometryAttribute({ componentDatatype: Cesium.ComponentDatatype.FLOAT, componentsPerAttribute: 3, values: normals }),
      }),
      indices: new Uint32Array(mesh.geometry.index?.array ?? Array.from({ length: sourcePositions.count }, (_, i) => i)),
      primitiveType: Cesium.PrimitiveType.TRIANGLES, boundingSphere: sphere,
    });
    const solid = collection.add(new Cesium.Primitive({
      show: !fullyClipped,
      geometryInstances: new Cesium.GeometryInstance({ geometry, id: entity, attributes: { color: Cesium.ColorGeometryInstanceAttribute.fromColor(color) } }),
      appearance: createComponentShaderAppearance(Cesium, alpha < 1, visualMetal, visualGlazed),
      shadows: ghost ? Cesium.ShadowMode.DISABLED : Cesium.ShadowMode.ENABLED,
      asynchronous: false,
    }));
    solid.componentId = component.id;
    if (pickBuilder && !fullyClipped) {
      const solidPrimIdx = pickBuilder.primitives.length;
      pickBuilder.primitives.push(solid);
      const occId = component.occurrence_id ?? component.id;
      const nonInstPayload: CesiumPickPayload = {
        entity,
        editableComponentId: component.id,
        occurrenceId: occId,
        patternId: component.pattern_id ?? (typeof component.metadata?.pattern_id === "string" ? component.metadata.pattern_id : null),
        typeId: component.type_id ?? (typeof component.metadata?.type_id === "string" ? component.metadata.type_id : null),
        zoneId: component.zone_id ?? (typeof component.metadata?.zone_id === "string" ? component.metadata.zone_id : null),
        assemblyId: component.assembly_id ?? (typeof component.metadata?.assembly_id === "string" ? component.metadata.assembly_id : null),
        hostComponentId: component.host_component_id ?? (typeof component.metadata?.host_component_id === "string" ? component.metadata.host_component_id : null),
      };
      const posAttr = mesh.geometry.getAttribute("position");
      let mMinX = Infinity, mMinY = Infinity, mMinZ = Infinity;
      let mMaxX = -Infinity, mMaxY = -Infinity, mMaxZ = -Infinity;
      if (posAttr && posAttr.count > 0) {
        for (let i = 0; i < posAttr.count; i += 1) {
          const vx = posAttr.getX(i), vy = posAttr.getY(i), vz = posAttr.getZ(i);
          if (vx < mMinX) mMinX = vx; if (vx > mMaxX) mMaxX = vx;
          if (vy < mMinY) mMinY = vy; if (vy > mMaxY) mMaxY = vy;
          if (vz < mMinZ) mMinZ = vz; if (vz > mMaxZ) mMaxZ = vz;
        }
        pickBuilder.add(local, mMinX, mMinY, mMinZ, mMaxX, mMaxY, mMaxZ, nonInstPayload, solidPrimIdx);
      }
    }
    // Real silhouette edges from the existing mesh; identity and picking remain on the solid.
    // Skip expensive edge-loop generation on internal batched detail layers (rebar_cages/pt_ducts/gusset_plates),
    // micro-hardware, instanced elements, or simplified viewport resolution to maintain 60 FPS.
    const isInstancedOrMicro =
      object.children.some((c) => c instanceof THREE.InstancedMesh) ||
      Boolean(component.universal?.identity?.catalog_id?.startsWith("hw.")) ||
      /bolt|fastener|nut|washer|anchor|rivet|screw|nail|stud|coupler/i.test(component.category || "") ||
      detailMode === "simplified";
    const skipEdges =
      component.structural_tier === "internal_structural_detail" ||
      INTERNAL_LAYERS.has(component.category.toLowerCase()) ||
      Array.isArray(component.metadata?.batched_segments) ||
      isInstancedOrMicro;
    if (!ghost && !fullyClipped && !skipEdges) {
      const edges = new THREE.EdgesGeometry(mesh.geometry, 30);
      const vertices = edges.getAttribute("position");
      const edgeColor = safeCssColor(selected.includes(component.id) ? "#6ce8ff" : (visualMetal ? "#20303d" : "#5e605b"));
      for (let i = 0; i < vertices.count; i += 2) {
        const worldPoints = [i, i + 1].map(index => {
          const p = new THREE.Vector3().fromBufferAttribute(vertices, index).applyMatrix4(local);
          return Cesium.Matrix4.multiplyByPoint(enu, new Cesium.Cartesian3(p.x, p.y, p.z), new Cesium.Cartesian3());
        });
        entities.add({ properties: { editableComponentId: component.id, transformEdge: true }, polyline: { positions: worldPoints, arcType: Cesium.ArcType.NONE, width: selected.includes(component.id) ? 2 : .65, material: edgeColor } });
      }
      edges.dispose();
    }
    releaseComponentObject(object);
    object = null;
    } catch (compErr) {
      if (object) {
        try {
          releaseComponentObject(object);
        } catch {
          // ignore cleanup failure on broken mesh
        }
        object = null;
      }
      console.warn(`[sandbox-cesium] Skipping malformed component ${component.id}:`, compErr);
    }
  }

  let instancedDrawCalls = 0;
  let instancedElementCount = 0;
  const enuArr = enu as unknown as number[];
  const enu0 = enuArr[0], enu1 = enuArr[1], enu2 = enuArr[2];
  const enu4 = enuArr[4], enu5 = enuArr[5], enu6 = enuArr[6];
  const enu8 = enuArr[8], enu9 = enuArr[9], enu10 = enuArr[10];
  const enu12 = enuArr[12], enu13 = enuArr[13], enu14 = enuArr[14];
  const MAX_MERGED_CHUNK_VERTS = 160_000;

  for (const bucket of instancedBuckets.values()) {
    if (bucket.hasBulkBounds) {
      const cx = 0.5 * (bucket.bulkMinX + bucket.bulkMaxX);
      const cy = 0.5 * (bucket.bulkMinY + bucket.bulkMaxY);
      const cz = 0.5 * (bucket.bulkMinZ + bucket.bulkMaxZ);
      const rad = Math.max(
        0.5,
        0.5 * Math.hypot(bucket.bulkMaxX - bucket.bulkMinX, bucket.bulkMaxY - bucket.bulkMinY, bucket.bulkMaxZ - bucket.bulkMinZ),
      );
      const worldBulkCenter = Cesium.Matrix4.multiplyByPoint(
        enu,
        new Cesium.Cartesian3(cx, cy, cz),
        new Cesium.Cartesian3(),
      );
      spheres.push(new Cesium.BoundingSphere(worldBulkCenter, rad));
    }
    if (bucket.merged && bucket.merged.count > 0) {
      const m = bucket.merged;
      const vCount = m.unitVCount;
      const iCount = m.unitICount;
      const instPerChunk = Math.max(1, Math.floor(MAX_MERGED_CHUNK_VERTS / Math.max(1, vCount)));
      for (let start = 0; start < m.count; start += instPerChunk) {
        const batchCount = Math.min(instPerChunk, m.count - start);
        const totalV = batchCount * vCount;
        const totalI = batchCount * iCount;
        const positions = new Float64Array(totalV * 3);
        const surfacePositions = new Float32Array(totalV * 3);
        const normals = new Float32Array(totalV * 3);
        const colors = new Uint8Array(totalV * 4);
        const indices = new Uint32Array(totalI);
        let cMinX = Infinity, cMinY = Infinity, cMinZ = Infinity;
        let cMaxX = -Infinity, cMaxY = -Infinity, cMaxZ = -Infinity;

        for (let bi = 0; bi < batchCount; bi += 1) {
          const instIdx = start + bi;
          const mOff = instIdx * 16;
          const l0 = m.localMats[mOff], l1 = m.localMats[mOff + 1], l2 = m.localMats[mOff + 2];
          const l4 = m.localMats[mOff + 4], l5 = m.localMats[mOff + 5], l6 = m.localMats[mOff + 6];
          const l8 = m.localMats[mOff + 8], l9 = m.localMats[mOff + 9], l10 = m.localMats[mOff + 10];
          const l12 = m.localMats[mOff + 12], l13 = m.localMats[mOff + 13], l14 = m.localMats[mOff + 14];

          // Upper 3x3 cofactor of localMat for exact normal transform under scaling
          const n00 = l5 * l10 - l9 * l6;
          const n01 = l6 * l8 - l10 * l4;
          const n02 = l4 * l9 - l8 * l5;
          const n10 = l9 * l2 - l1 * l10;
          const n11 = l10 * l0 - l2 * l8;
          const n12 = l8 * l1 - l0 * l9;
          const n20 = l1 * l6 - l5 * l2;
          const n21 = l2 * l4 - l6 * l0;
          const n22 = l0 * l5 - l4 * l1;

          const cOff = instIdx * 4;
          const cr = m.rgbaBytes[cOff];
          const cg = m.rgbaBytes[cOff + 1];
          const cb = m.rgbaBytes[cOff + 2];
          const ca = m.rgbaBytes[cOff + 3];

          const baseV = bi * vCount;
          for (let vi = 0; vi < vCount; vi += 1) {
            const uOff = vi * 3;
            const vx = m.unitPos[uOff], vy = m.unitPos[uOff + 1], vz = m.unitPos[uOff + 2];
            const lx = l0 * vx + l4 * vy + l8 * vz + l12;
            const ly = l1 * vx + l5 * vy + l9 * vz + l13;
            const lz = l2 * vx + l6 * vy + l10 * vz + l14;
            if (lx < cMinX) cMinX = lx; if (lx > cMaxX) cMaxX = lx;
            if (ly < cMinY) cMinY = ly; if (ly > cMaxY) cMaxY = ly;
            if (lz < cMinZ) cMinZ = lz; if (lz > cMaxZ) cMaxZ = lz;

            const outOff = (baseV + vi) * 3;
            surfacePositions[outOff] = lx;
            surfacePositions[outOff + 1] = ly;
            surfacePositions[outOff + 2] = lz;
            positions[outOff] = enu0 * lx + enu4 * ly + enu8 * lz + enu12;
            positions[outOff + 1] = enu1 * lx + enu5 * ly + enu9 * lz + enu13;
            positions[outOff + 2] = enu2 * lx + enu6 * ly + enu10 * lz + enu14;

            const unx = m.unitNorm[uOff], uny = m.unitNorm[uOff + 1], unz = m.unitNorm[uOff + 2];
            const lnx = n00 * unx + n10 * uny + n20 * unz;
            const lny = n01 * unx + n11 * uny + n21 * unz;
            const lnz = n02 * unx + n12 * uny + n22 * unz;
            let wnx = enu0 * lnx + enu4 * lny + enu8 * lnz;
            let wny = enu1 * lnx + enu5 * lny + enu9 * lnz;
            let wnz = enu2 * lnx + enu6 * lny + enu10 * lnz;
            const nLen = Math.hypot(wnx, wny, wnz);
            if (nLen > 1e-8) {
              wnx /= nLen; wny /= nLen; wnz /= nLen;
            } else {
              wnx = 0; wny = 0; wnz = 1;
            }
            normals[outOff] = wnx;
            normals[outOff + 1] = wny;
            normals[outOff + 2] = wnz;

            const outColorOff = (baseV + vi) * 4;
            colors[outColorOff] = cr;
            colors[outColorOff + 1] = cg;
            colors[outColorOff + 2] = cb;
            colors[outColorOff + 3] = ca;
          }

          const baseI = bi * iCount;
          for (let ii = 0; ii < iCount; ii += 1) {
            indices[baseI + ii] = baseV + m.unitIdx[ii];
          }
        }

        const cx = 0.5 * (cMinX + cMaxX);
        const cy = 0.5 * (cMinY + cMaxY);
        const cz = 0.5 * (cMinZ + cMaxZ);
        const cRad = Math.max(0.5, 0.5 * Math.hypot(cMaxX - cMinX, cMaxY - cMinY, cMaxZ - cMinZ));
        const chunkWorldCenter = Cesium.Matrix4.multiplyByPoint(
          enu,
          new Cesium.Cartesian3(cx, cy, cz),
          new Cesium.Cartesian3(),
        );
        const chunkGeometry = new Cesium.Geometry({
          attributes: Object.assign(new Cesium.GeometryAttributes(), {
            position: new Cesium.GeometryAttribute({
              componentDatatype: Cesium.ComponentDatatype.DOUBLE,
              componentsPerAttribute: 3,
              values: positions,
            }),
            surfacePosition: new Cesium.GeometryAttribute({
              componentDatatype: Cesium.ComponentDatatype.FLOAT,
              componentsPerAttribute: 3,
              values: surfacePositions,
            }),
            normal: new Cesium.GeometryAttribute({
              componentDatatype: Cesium.ComponentDatatype.FLOAT,
              componentsPerAttribute: 3,
              values: normals,
            }),
            color: new Cesium.GeometryAttribute({
              componentDatatype: Cesium.ComponentDatatype.UNSIGNED_BYTE ?? 5121,
              componentsPerAttribute: 4,
              normalize: true,
              values: colors,
            }),
          }),
          indices,
          primitiveType: Cesium.PrimitiveType.TRIANGLES,
          boundingSphere: new Cesium.BoundingSphere(chunkWorldCenter, cRad),
        });
        const prim = collection.add(
          new Cesium.Primitive({
            geometryInstances: [
              new Cesium.GeometryInstance({
                geometry: chunkGeometry,
                id: `merged:${bucket.primitiveIndex}:${start}`,
              }),
            ],
            releaseGeometryInstances: true,
            appearance: createComponentShaderAppearance(
              Cesium,
              bucket.translucent,
              bucket.visualMetal,
              bucket.visualGlazed,
            ),
            shadows: Cesium.ShadowMode.DISABLED,
            asynchronous: false,
          }),
        );
        (prim as { _struvoMergedChunk?: boolean })._struvoMergedChunk = true;
        if (pickBuilder && bucket.primitiveIndex >= 0 && !pickBuilder.primitives[bucket.primitiveIndex]) {
          pickBuilder.primitives[bucket.primitiveIndex] = prim;
        }
        instancedDrawCalls += 1;
      }
      instancedElementCount += m.count;
      bucket.merged = null;
      continue;
    }
    const count = bucket.instances.length;
    if (count > 0) {
      const prim = collection.add(
        new Cesium.Primitive({
          geometryInstances: bucket.instances,
          releaseGeometryInstances: true,
          appearance: createComponentShaderAppearance(
            Cesium,
            bucket.translucent,
            bucket.visualMetal,
            bucket.visualGlazed,
          ),
          shadows: Cesium.ShadowMode.ENABLED,
          asynchronous: false,
        }),
      );
      if (pickBuilder && bucket.primitiveIndex >= 0) {
        pickBuilder.primitives[bucket.primitiveIndex] = prim;
      }
      instancedDrawCalls += 1;
      instancedElementCount += count;
    }
  }
  instancedBuckets.clear();

  const platform = !ghost && readPlatform(doc), members = platformMembers(doc);
  if (platform && members) {
    const deck=members[0], column=members[5];
    const base=column.transform.position[2]-(column.geometry.kind === "box" ? column.geometry.size[2]/2 : 0);
    const rotation=deck.transform.rotation_deg[2]*Math.PI/180;
    const world=(x:number,y:number,z:number)=>{
      const p=new THREE.Vector3(deck.transform.position[0]+x*Math.cos(rotation)-y*Math.sin(rotation),deck.transform.position[1]+x*Math.sin(rotation)+y*Math.cos(rotation),base+z).applyMatrix4(heading);
      return Cesium.Matrix4.multiplyByPoint(enu,new Cesium.Cartesian3(p.x,p.y,p.z),new Cesium.Cartesian3());
    };
    const {length:l,width:w,height:h}=platform;
    const dims: [string,number,[number,number,number],[number,number,number]][] = [
      ["Length",l,[-l/2,-w/2-0.45,h],[l/2,-w/2-0.45,h]],
      ["Width",w,[l/2+0.45,-w/2,h],[l/2+0.45,w/2,h]],
      ["Deck height",h,[-l/2-0.45,-w/2,0],[-l/2-0.45,-w/2,h]],
    ];
    for(const [name,value,a,b] of dims) entities.add({id:`platform-dimension:${name}`,position:world((a[0]+b[0])/2,(a[1]+b[1])/2,(a[2]+b[2])/2),
      polyline:{positions:[world(...a),world(...b)],width:2,material:Cesium.Color.fromCssColorString("#a9dcff"),depthFailMaterial:Cesium.Color.fromCssColorString("#a9dcff")},
      label:{text:`${name} ${Number(value.toFixed(3))} m`,font:"500 12px sans-serif",fillColor:Cesium.Color.WHITE,showBackground:true,backgroundColor:Cesium.Color.BLACK.withAlpha(0.8),pixelOffset:new Cesium.Cartesian2(name === "Width" ? 40 : name === "Deck height" ? -45 : 0,name === "Deck height" ? 12 : -16),distanceDisplayCondition:new Cesium.DistanceDisplayCondition(0,Math.max(l,w,h)*16),disableDepthTestDistance:Infinity}});
  }
  if (clashFocus) {
    const localPt = new THREE.Vector3(
      clashFocus.centroid[0],
      clashFocus.centroid[1],
      clashFocus.centroid[2],
    ).applyMatrix4(heading);
    const worldClashPt = Cesium.Matrix4.multiplyByPoint(
      enu,
      new Cesium.Cartesian3(localPt.x, localPt.y, localPt.z),
      new Cesium.Cartesian3(),
    );
    const penSuffix =
      typeof clashFocus.penetrationMm === "number" && clashFocus.penetrationMm > 0
        ? ` · ${clashFocus.penetrationMm.toFixed(1)} mm`
        : "";
    entities.add({
      id: `bim-clash-marker:${clashFocus.issueId}`,
      position: worldClashPt,
      point: {
        pixelSize: 13,
        color: Cesium.Color.fromCssColorString("#EF4444"),
        outlineColor: Cesium.Color.WHITE,
        outlineWidth: 2.5,
        disableDepthTestDistance: Number.POSITIVE_INFINITY,
      },
      label: {
        text: `${clashFocus.label || `CLASH #${clashFocus.issueId}`}${penSuffix}`,
        font: "600 12px sans-serif",
        fillColor: Cesium.Color.WHITE,
        showBackground: true,
        backgroundColor: Cesium.Color.fromCssColorString("#7F1D1D").withAlpha(0.9),
        pixelOffset: new Cesium.Cartesian2(0, -18),
        verticalOrigin: Cesium.VerticalOrigin.BOTTOM,
        disableDepthTestDistance: Number.POSITIVE_INFINITY,
      },
    });
  }

  return {
    collection,
    bounds: spheres.length ? Cesium.BoundingSphere.fromBoundingSpheres(spheres) : null,
    instancedDrawCalls,
    instancedElementCount,
    pickMetadataMap,
    pickIndex: pickBuilder ? pickBuilder.build(enu) : null,
  };
}
