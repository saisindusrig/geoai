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

/** Component meshes retain the document's east/north/up axes. */
export function componentObject(
  component: EditableModelComponent,
  options?: { detail?: HardwareGeometryDetail },
): THREE.Group {
  const group = new THREE.Group();
  group.userData.componentId = component.id;
  group.position.fromArray(component.transform.position);
  group.rotation.order = componentRotationOrder(component);
  group.rotation.set(...component.transform.rotation_deg.map(THREE.MathUtils.degToRad) as [number, number, number]);
  group.scale.fromArray(component.transform.scale);
  const geometry = component.geometry;
  const material = new THREE.MeshStandardMaterial({ color: component.material.color, roughness: component.material.roughness, metalness: component.material.metalness });
  const native = nativeGeometry(component, options?.detail ?? "detailed");
  // Native geometry already includes the instance scale.
  if (native) group.scale.setScalar(1);
  const sharedHardwareGeom = native ??
    catalogPartGeometry(component) ??
    getSharedTempWorksGeometry(component, options?.detail ?? "detailed") ??
    getSharedSpecialInfraGeometry(component, options?.detail ?? "detailed") ??
    getSharedTransportGeometry(component, options?.detail ?? "detailed") ??
    getSharedMepGeometry(component, options?.detail ?? "detailed") ??
    getSharedArchGeometry(component, options?.detail ?? "detailed") ??
    getSharedStructuralGeometry(component, options?.detail ?? "detailed") ??
    getSharedGeotechGeometry(component, options?.detail ?? "detailed") ??
    getSharedDetailingGeometry(component, options?.detail ?? "detailed") ??
    getSharedHardwareGeometry(component, options?.detail ?? "detailed");
  const batchedRaw = component.metadata?.batched_segments ?? component.metadata?.segments;
  let mesh: THREE.Mesh;
  if (sharedHardwareGeom) {
    mesh = new THREE.Mesh(sharedHardwareGeom, material);
  } else if (Array.isArray(batchedRaw) && batchedRaw.length > 0) {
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
    mesh = new THREE.Mesh(
      merged ?? new THREE.BoxGeometry(...(geometry.kind === "box" || geometry.kind === "extrusion" ? geometry.size : [0.5, 0.5, 0.5])),
      material,
    );
  } else if (geometry.kind === "cad_mesh") {
    mesh = new THREE.Mesh(cadBufferGeometry(geometry), material);
  } else if (geometry.kind === "extrusion" && Array.isArray(geometry.footprint_xy) && geometry.footprint_xy.length >= 3) {
    const shape = new THREE.Shape();
    geometry.footprint_xy.forEach(([x, y], index) => {
      if (index === 0) shape.moveTo(x, y);
      else shape.lineTo(x, y);
    });
    shape.closePath();
    const depth = Math.max(0.02, Number(geometry.height_m ?? geometry.size?.[2] ?? 1));
    const extruded = new THREE.ExtrudeGeometry(shape, { depth, bevelEnabled: false, curveSegments: 24 });
    extruded.translate(0, 0, -depth / 2);
    mesh = new THREE.Mesh(extruded, material);
  } else if (geometry.kind === "box" || geometry.kind === "extrusion") {
    mesh = new THREE.Mesh(new THREE.BoxGeometry(...geometry.size), material);
  } else if (geometry.kind === "cylinder" || geometry.kind === "sweep") {
    const start = new THREE.Vector3().fromArray(geometry.start);
    const end = new THREE.Vector3().fromArray(geometry.end);
    const direction = end.clone().sub(start);
    mesh = new THREE.Mesh(new THREE.CylinderGeometry(geometry.radius_m, geometry.radius_m, direction.length(), 40), material);
    mesh.position.copy(start.add(end).multiplyScalar(0.5));
    mesh.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), direction.normalize());
  } else {
    material.dispose();
    throw new Error("External model assets are not supported in the sandbox.");
  }
  mesh.castShadow = true; mesh.receiveShadow = true;
  group.add(mesh);
  return group;
}

export function releaseComponentObject(root: THREE.Object3D) {
  root.traverse((object) => {
    if (object instanceof THREE.Sprite) { object.material.map?.dispose(); object.material.dispose(); }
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
