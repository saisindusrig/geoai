import * as THREE from "three";
import { componentObject, releaseComponentObject } from "./sandbox-geometry";
import type { EditableModelComponent } from "./types";
import {
  runOverlapsInWorker,
  type GeometryOverlapResult,
  type GeometryWorkerAabbItem,
} from "./workers/geometry-worker-client";

const WORKER_COMPONENT_THRESHOLD = 50;

/** Geometric envelopes only: never interpret overlap as connectivity or capacity. */
export function componentOverlaps(components: EditableModelComponent[]): GeometryOverlapResult[] {
  const boxes = components.flatMap((c) => {
    try {
      const o = componentObject(c);
      o.updateMatrixWorld(true);
      const box = new THREE.Box3().setFromObject(o);
      releaseComponentObject(o);
      return [{ c, box }];
    } catch {
      return [];
    }
  });
  const result: GeometryOverlapResult[] = [];
  for (let i = 0; i < boxes.length; i++) {
    for (let j = i + 1; j < boxes.length; j++) {
      const a = boxes[i], b = boxes[j];
      if (!a.box.intersectsBox(b.box)) continue;
      const size = a.box.clone().intersect(b.box).getSize(new THREE.Vector3());
      if (Math.min(size.x, size.y, size.z) < 1e-6) continue;
      result.push({
        a: a.c.id,
        b: b.c.id,
        kind:
          JSON.stringify([a.c.geometry, a.c.transform]) ===
          JSON.stringify([b.c.geometry, b.c.transform])
            ? "duplicate"
            : "envelope overlap",
      });
    }
  }
  return result;
}

/**
 * Offloads large-assembly AABB overlap checks to a local Web Worker (sweep-and-prune)
 * when available, falling back cleanly to synchronous execution for small assemblies or SSR.
 */
export async function componentOverlapsAsync(
  components: EditableModelComponent[],
): Promise<GeometryOverlapResult[]> {
  if (components.length <= WORKER_COMPONENT_THRESHOLD) {
    return componentOverlaps(components);
  }
  const items: GeometryWorkerAabbItem[] = components.flatMap((c) => {
    try {
      const o = componentObject(c);
      o.updateMatrixWorld(true);
      const box = new THREE.Box3().setFromObject(o);
      releaseComponentObject(o);
      return [
        {
          id: c.id,
          min: [box.min.x, box.min.y, box.min.z],
          max: [box.max.x, box.max.y, box.max.z],
          signature: JSON.stringify([c.geometry, c.transform]),
        },
      ];
    } catch {
      return [];
    }
  });
  const workerResult = await runOverlapsInWorker(items);
  return workerResult ?? componentOverlaps(components);
}
