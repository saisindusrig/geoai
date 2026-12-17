import * as THREE from "three";
import type { EditableModelComponent } from "@/lib/types";
import { componentRotationOrder } from "./editor-transform";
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

type BatchedSegment = {
  kind?: string;
  start: [number, number, number];
  end: [number, number, number];
  radius_m?: number;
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

function buildBatchedSegmentsGeometry(
  segments: BatchedSegment[],
  centerOrigin: [number, number, number],
  rotationDeg: [number, number, number],
  radialSegments = 14,
): THREE.BufferGeometry | null {
  const parts: THREE.BufferGeometry[] = [];
  const up = new THREE.Vector3(0, 1, 0);
  const centerVec = new THREE.Vector3(...centerOrigin);
  const invQuat = new THREE.Quaternion()
    .setFromEuler(new THREE.Euler(...(rotationDeg.map(THREE.MathUtils.degToRad) as [number, number, number]), "ZYX"))
    .invert();
  for (const seg of segments) {
    if (!Array.isArray(seg.start) || !Array.isArray(seg.end)) continue;
    const start = new THREE.Vector3(...seg.start).sub(centerVec).applyQuaternion(invQuat);
    const end = new THREE.Vector3(...seg.end).sub(centerVec).applyQuaternion(invQuat);
    const dir = end.clone().sub(start);
    const len = dir.length();
    if (!Number.isFinite(len) || len < 1e-4) continue;
    const r = Math.max(0.004, Number(seg.radius_m ?? 0.025));
    const cyl = new THREE.CylinderGeometry(r, r, len, radialSegments, 1, false);
    const q = new THREE.Quaternion().setFromUnitVectors(up, dir.normalize());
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

function extractInstanceTransforms(component: EditableModelComponent): THREE.Matrix4[] {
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

function isMicroHardwareOrInstanced(component: EditableModelComponent, instanceCount = 1): boolean {
  if (instanceCount >= 2) return true;
  const cid = component.universal?.identity?.catalog_id ?? "";
  if (cid.startsWith("hw.")) return true;
  return /bolt|fastener|nut|washer|anchor|rivet|screw|nail|stud|coupler/i.test(component.category || "");
}

function resolveComponentBufferGeometry(
  component: EditableModelComponent,
  detail: HardwareGeometryDetail,
): { bufferGeometry: THREE.BufferGeometry; localTransform?: THREE.Matrix4 } | null {
  const geometry = component.geometry;
  const native = nativeGeometry(component, detail);
  const sharedHardwareGeom = native ??
    catalogPartGeometry(component) ??
    getSharedTempWorksGeometry(component, detail) ??
    getSharedSpecialInfraGeometry(component, detail) ??
    getSharedTransportGeometry(component, detail) ??
    getSharedMepGeometry(component, detail) ??
    getSharedArchGeometry(component, detail) ??
    getSharedStructuralGeometry(component, detail) ??
    getSharedGeotechGeometry(component, detail) ??
    getSharedDetailingGeometry(component, detail) ??
    getSharedHardwareGeometry(component, detail);

  if (sharedHardwareGeom) {
    return { bufferGeometry: sharedHardwareGeom };
  }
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
    );
    return {
      bufferGeometry:
        merged ??
        new THREE.BoxGeometry(
          ...(geometry.kind === "box" || geometry.kind === "extrusion" ? geometry.size : [0.5, 0.5, 0.5]),
        ),
    };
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
  const material = new THREE.MeshStandardMaterial({ color: component.material.color, roughness: component.material.roughness, metalness: component.material.metalness });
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

function componentBatchSignature(component: EditableModelComponent): string | null {
  if (extractInstanceTransforms(component).length >= 2) return null;
  const u = component.universal;
  if (u?.identity?.catalog_id) {
    return [
      "u",
      u.identity.catalog_id,
      u.identity.variant ?? "",
      component.material.color,
      component.material.roughness,
      component.material.metalness,
    ].join("|");
  }
  if (component.geometry.kind === "box") {
    return [
      "box",
      component.category,
      component.geometry.size.join("x"),
      component.material.color,
      component.material.roughness,
      component.material.metalness,
    ].join("|");
  }
  return null;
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
      color: proto.material.color,
      roughness: proto.material.roughness,
      metalness: proto.material.metalness,
    });
    const instanced = new THREE.InstancedMesh(resolved.bufferGeometry, material, groupComps.length);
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
