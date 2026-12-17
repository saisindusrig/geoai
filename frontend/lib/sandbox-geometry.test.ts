import { describe, expect, it, vi } from "vitest";
import * as THREE from "three";
import { buildInstancedComponentsGroup, componentObject, ENU_TO_GRID, releaseComponentObject } from "./sandbox-geometry";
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
});
