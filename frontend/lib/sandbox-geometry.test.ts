import { describe, expect, it, vi } from "vitest";
import * as THREE from "three";
import {
  buildBatchedSegmentsGeometry,
  buildInstancedComponentsGroup,
  componentObject,
  ENU_TO_GRID,
  releaseComponentObject,
  resolveComponentBufferGeometry,
} from "./sandbox-geometry";
import type { EditableModelComponent } from "./types";

const box: EditableModelComponent = {
  id: "box", parent_id: null, name: "Box", category: "building", visible: true, locked: false,
  geometry: { kind: "box", size: [2, 4, 6] },
  transform: { position: [10, 20, 3], rotation_deg: [0, 0, 0], scale: [1, 1, 1] },
  material: { name: "Concrete", color: "#60a5fa", roughness: 0.75, metalness: 0 },
};

describe("sandbox geometry coordinate parity", () => {
  it("maps document east/north/up into grid east/up/south", () => {
    const point = new THREE.Vector3(10, 20, 3).applyMatrix4(ENU_TO_GRID);
    expect(point.x).toBeCloseTo(10);
    expect(point.y).toBeCloseTo(3);
    expect(point.z).toBeCloseTo(-20);
  });

  it("retains the dimensions and coordinate axes of a document box", () => {
    const object = componentObject(box);
    const bounds = new THREE.Box3().setFromObject(object);
    expect(bounds.getCenter(new THREE.Vector3()).toArray()).toEqual([10, 20, 3]);
    expect(bounds.getSize(new THREE.Vector3()).toArray()).toEqual([2, 4, 6]);
    releaseComponentObject(object);
  });

  it("applies cylinder endpoints, rotation, translation, and nonuniform scale", () => {
    const cylinder = componentObject({ ...box, geometry: { kind: "cylinder", start: [0, 0, 0], end: [0, 0, 10], radius_m: 1 }, transform: { position: [5, 6, 7], rotation_deg: [90, 0, 0], scale: [2, 3, 1] } });
    const bounds = new THREE.Box3().setFromObject(cylinder);
    const center = bounds.getCenter(new THREE.Vector3());
    const size = bounds.getSize(new THREE.Vector3());
    expect(center.x).toBeCloseTo(5);
    expect(center.y).toBeCloseTo(1);
    expect(center.z).toBeCloseTo(7);
    expect(size.x).toBeCloseTo(4);
    expect(size.y).toBeCloseTo(10);
    expect(size.z).toBeCloseTo(6);
    releaseComponentObject(cylinder);
  });

  it("merges batched rebar segments into one multi-triangle BufferGeometry", () => {
    const rebar = componentObject({
      ...box,
      id: "rebar-1",
      category: "rebar_cages",
      metadata: {
        batched_segments: [
          { start: [9, 19, 0], end: [9, 19, 6], radius_m: 0.025 },
          { start: [11, 21, 0], end: [11, 21, 6], radius_m: 0.025 },
        ],
      },
    });
    const mesh = rebar.children[0] as THREE.Mesh;
    expect(mesh.geometry.getAttribute("position").count).toBeGreaterThan(40);
    releaseComponentObject(rebar);
  });

  it("builds extruded 3D geometry from polygon footprint_xy and height_m", () => {
    const ext = componentObject({
      ...box,
      id: "wingwall-1",
      category: "wingwalls",
      geometry: {
        kind: "extrusion",
        size: [8, 4, 5],
        footprint_xy: [[-4, -2], [4, -2], [3, 2], [-3, 2]],
        height_m: 5,
      },
    });
    const bounds = new THREE.Box3().setFromObject(ext);
    const size = bounds.getSize(new THREE.Vector3());
    expect(size.x).toBeCloseTo(8);
    expect(size.y).toBeCloseTo(4);
    expect(size.z).toBeCloseTo(5);
    releaseComponentObject(ext);
  });

  it("uses THREE.InstancedMesh for multi-instance sub-parts (count >= 2), omits EdgesGeometry, and disposes buffers cleanly", () => {
    const instancedComp: EditableModelComponent = {
      ...box,
      id: "bolts-cluster",
      category: "bolts_fasteners",
      geometry: { kind: "box", size: [0.04, 0.04, 0.12] },
      transform: { position: [0, 0, 0], rotation_deg: [0, 0, 0], scale: [1, 1, 1] },
      metadata: {
        instance_transforms: [
          { position: [0, 0, 0] },
          { position: [0.2, 0, 0] },
          { position: [0.4, 0, 0] },
        ],
      },
    };
    const obj = componentObject(instancedComp);
    const meshes: THREE.Mesh[] = [];
    const instancedMeshes: THREE.InstancedMesh[] = [];
    const edgeLines: THREE.Object3D[] = [];
    obj.traverse((child) => {
      if (child instanceof THREE.Mesh) meshes.push(child);
      if (child instanceof THREE.InstancedMesh) instancedMeshes.push(child);
      if (child instanceof THREE.Line || child instanceof THREE.LineSegments) edgeLines.push(child);
    });
    expect(instancedMeshes).toHaveLength(1);
    expect(meshes).toHaveLength(1);
    expect(instancedMeshes[0].count).toBe(3);
    expect(instancedMeshes[0].userData.omitEdges).toBe(true);
    expect(edgeLines).toHaveLength(0);

    const disposeInstanced = vi.spyOn(instancedMeshes[0], "dispose");
    const disposeGeom = vi.spyOn(instancedMeshes[0].geometry, "dispose");
    releaseComponentObject(obj);
    expect(disposeInstanced).toHaveBeenCalledOnce();
    expect(disposeGeom).toHaveBeenCalledOnce();
  });

  it("batches repeated document components (count >= 2) into THREE.InstancedMesh via buildInstancedComponentsGroup", () => {
    const repeated: EditableModelComponent[] = [0, 1, 2].map((i) => ({
      ...box,
      id: `bolt-${i}`,
      category: "bolts_fasteners",
      geometry: { kind: "box", size: [0.03, 0.03, 0.08] },
      transform: { position: [i * 0.25, 0, 0], rotation_deg: [0, 0, 0], scale: [1, 1, 1] },
    }));
    const group = buildInstancedComponentsGroup(repeated);
    const instancedMeshes: THREE.InstancedMesh[] = [];
    group.traverse((child) => {
      if (child instanceof THREE.InstancedMesh) instancedMeshes.push(child);
    });
    expect(instancedMeshes).toHaveLength(1);
    expect(instancedMeshes[0].count).toBe(3);
    expect(instancedMeshes[0] instanceof THREE.Mesh).toBe(true);
    const disposeSpy = vi.spyOn(instancedMeshes[0], "dispose");
    releaseComponentObject(group);
    expect(disposeSpy).toHaveBeenCalledOnce();
  });

  it("merges hex_nut, hex_head, washer, box, and cylinder batched_segments and prioritizes them over single-bolt hardware defaults", () => {
    const boltCluster: EditableModelComponent = {
      ...box,
      id: "eave-bolts-cluster",
      category: "bolts_fasteners",
      geometry: { kind: "box", size: [0.2, 0.3, 0.6] },
      transform: { position: [0, 0, 9], rotation_deg: [0, 0, 0], scale: [1, 1, 1] },
      metadata: {
        catalog_key: "m24_hex_bolt",
        batched_segments: [
          { kind: "cylinder", start: [-0.08, 0.05, 8.9], end: [0.08, 0.05, 8.9], radius_m: 0.012 },
          { kind: "hex_head", center: [-0.085, 0.05, 8.9], normal: [-1, 0, 0], across_flats_m: 0.036, height_m: 0.016 },
          { kind: "washer", center: [0.072, 0.05, 8.9], normal: [1, 0, 0], outer_radius_m: 0.022, inner_radius_m: 0.013, thickness_m: 0.004 },
          { kind: "hex_nut", center: [0.088, 0.05, 8.9], normal: [1, 0, 0], across_flats_m: 0.036, height_m: 0.022, bore_radius_m: 0.012 },
          { kind: "box", center: [0, 0, 9.0], size: [0.04, 0.25, 0.02], rotation_z_deg: 0 },
        ],
      },
    };

    const directMerged = buildBatchedSegmentsGeometry(
      boltCluster.metadata!.batched_segments as NonNullable<Parameters<typeof buildBatchedSegmentsGeometry>[0]>,
      [0, 0, 9],
      [0, 0, 0],
    );
    expect(directMerged).not.toBeNull();
    const resolved = resolveComponentBufferGeometry(boltCluster, "detailed");
    expect(resolved).not.toBeNull();
    expect(resolved!.bufferGeometry.getAttribute("position").count).toBeGreaterThan(200);
    resolved!.bufferGeometry.dispose();
    directMerged!.dispose();
  });

  it("does not batch legacy components lacking universal.geometry when box sizes differ and falls back on null/empty material color", () => {
    const mk = (id: string, size: [number, number, number], material: unknown) => ({
      id,
      parent_id: null,
      name: id,
      category: "road",
      visible: true,
      locked: false,
      geometry: { kind: "box", size },
      transform: { position: [0, 0, 0], rotation_deg: [0, 0, 0], scale: [1, 1, 1] },
      material,
      universal: {
        identity: { component_id: id, catalog_id: "tr.road.flexible_pavement", variant: "HWY-4LANE-FLEX" },
      },
    }) as unknown as EditableModelComponent;

    const a = mk("seg-1", [14, 25, 0.62], null);
    const b = mk("seg-2", [14, 10, 0.62], { color: "" });
    const group = buildInstancedComponentsGroup([a, b]);
    const instanced = group.children.filter((c) => c instanceof THREE.InstancedMesh);
    expect(instanced).toHaveLength(0);
    expect(group.children).toHaveLength(2);
    const objA = componentObject(a);
    const matA = (objA.children[0] as THREE.Mesh).material as THREE.MeshStandardMaterial;
    expect(matA.color.getHexString()).toBe("94a3b8");
    releaseComponentObject(objA);
    group.children.forEach((child) => {
      if (child instanceof THREE.Group) releaseComponentObject(child);
    });
  });
});
