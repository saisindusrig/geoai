import { describe, expect, it } from "vitest";
import type * as CesiumTypes from "cesium";
import { buildSandboxMapPrimitives, extractCesiumPickPayload, pickSandboxRay } from "./sandbox-cesium";
import type { EditableModelDocument } from "./types";

function makeMinimalCesiumMock() {
  class Matrix4 {
    0 = 1; 1 = 0; 2 = 0; 3 = 0;
    4 = 0; 5 = 1; 6 = 0; 7 = 0;
    8 = 0; 9 = 0; 10 = 1; 11 = 0;
    12 = 0; 13 = 0; 14 = 0; 15 = 1;
    constructor(...args: number[]) {
      if (args.length === 16) {
        // row-major constructor -> column-major storage
        for (let r = 0; r < 4; r += 1) {
          for (let c = 0; c < 4; c += 1) {
            (this as unknown as number[])[c * 4 + r] = args[r * 4 + c];
          }
        }
      }
    }
    static multiply(a: Matrix4, b: Matrix4, res: Matrix4) {
      const A = a as unknown as number[];
      const B = b as unknown as number[];
      const R = res as unknown as number[];
      for (let c = 0; c < 4; c += 1) {
        for (let r = 0; r < 4; r += 1) {
          R[c * 4 + r] =
            A[0 * 4 + r] * B[c * 4 + 0] +
            A[1 * 4 + r] * B[c * 4 + 1] +
            A[2 * 4 + r] * B[c * 4 + 2] +
            A[3 * 4 + r] * B[c * 4 + 3];
        }
      }
      return res;
    }
    static multiplyByPoint(m: Matrix4, p: Cartesian3, res: Cartesian3) {
      const M = m as unknown as number[];
      res.x = M[0] * p.x + M[4] * p.y + M[8] * p.z + M[12];
      res.y = M[1] * p.x + M[5] * p.y + M[9] * p.z + M[13];
      res.z = M[2] * p.x + M[6] * p.y + M[10] * p.z + M[14];
      return res;
    }
  }
  class Cartesian3 {
    constructor(public x = 0, public y = 0, public z = 0) {}
    static fromDegrees(lng: number, lat: number, h = 0) {
      return new Cartesian3(lng, lat, h);
    }
  }
  class BoundingSphere {
    constructor(public center = new Cartesian3(), public radius = 1) {}
    static fromVertices(arr: Float64Array) {
      return new BoundingSphere(new Cartesian3(arr[0] ?? 0, arr[1] ?? 0, arr[2] ?? 0), 1);
    }
    static fromBoundingSpheres(spheres: BoundingSphere[]) {
      return spheres[0] ?? new BoundingSphere();
    }
  }
  class Color {
    constructor(public red = 1, public green = 1, public blue = 1, public alpha = 1) {}
    withAlpha(a: number) { return new Color(this.red, this.green, this.blue, a); }
    static fromCssColorString() { return new Color(0.5, 0.5, 0.5, 1); }
    static lerp(a: Color, _b: Color, _t: number, res: Color) { return Object.assign(res, a); }
  }
  const createdPrimitives: Array<{
    geometryInstances: Array<{ geometry?: { attributes?: Record<string, { values: unknown; componentDatatype?: unknown; normalize?: boolean }> } }>;
    releaseGeometryInstances?: boolean;
    prim: Record<string, unknown>;
  }> = [];
  const Cesium = {
    Matrix4,
    Cartesian3,
    Cartesian4: class { constructor(public x = 0, public y = 0, public z = 0, public w = 0) {} },
    BoundingSphere,
    Color,
    Transforms: { eastNorthUpToFixedFrame: () => new Matrix4() },
    PrimitiveCollection: class {
      items: unknown[] = [];
      add(p: unknown) { this.items.push(p); return p; }
    },
    Geometry: class { constructor(public opts: { attributes: Record<string, { values: Float64Array | Float32Array | Uint8Array }> }) { this.attributes = opts.attributes; } attributes: Record<string, { values: Float64Array | Float32Array | Uint8Array }>; },
    GeometryAttributes: class {},
    GeometryAttribute: class { constructor(public opts: unknown) { Object.assign(this, opts); } },
    ComponentDatatype: { DOUBLE: "DOUBLE", FLOAT: "FLOAT", UNSIGNED_BYTE: "UNSIGNED_BYTE" },
    PrimitiveType: { TRIANGLES: "TRIANGLES" },
    GeometryInstance: class { constructor(public opts: { id?: unknown; geometry: unknown }) { Object.assign(this, opts); } },
    ColorGeometryInstanceAttribute: { fromColor: () => ({}) },
    PerInstanceColorAppearance: class { constructor(public opts: unknown) {} },
    Primitive: class {
      shadows?: unknown;
      constructor(public opts: { geometryInstances: Array<{ geometry?: { attributes?: Record<string, { values: unknown; componentDatatype?: unknown; normalize?: boolean }> } }>; releaseGeometryInstances?: boolean; shadows?: unknown }) {
        this.shadows = opts.shadows;
        createdPrimitives.push({
          geometryInstances: [...opts.geometryInstances],
          releaseGeometryInstances: opts.releaseGeometryInstances,
          prim: this as unknown as Record<string, unknown>,
        });
      }
    },
    ShadowMode: { ENABLED: 1, DISABLED: 0 },
  };
  return { Cesium: Cesium as unknown as typeof CesiumTypes, createdPrimitives };
}

describe("buildSandboxMapPrimitives bulk instancing", () => {
  it("batches bulk occurrence_patterns without creating per-bolt Cesium Entities while resolving pickMetadataMap", () => {
    const { Cesium, createdPrimitives } = makeMinimalCesiumMock();
    const addedEntities: unknown[] = [];
    const entities = {
      add: (e: unknown) => {
        addedEntities.push(e);
        return e;
      },
      values: addedEntities,
    } as unknown as CesiumTypes.EntityCollection;

    const doc: EditableModelDocument = {
      schema_version: 1,
      project_id: 99,
      scenario_id: 1,
      project_type: "building",
      units: "metric",
      origin: { lng: 77.59, lat: 12.97, elevation_m: 0, heading_deg: 0 },
      generator_parameters: {},
      components: [],
      type_definitions: {
        bolt_m20: {
          type_id: "bolt_m20",
          name: "Bolt M20",
          category: "bolts_fasteners",
          geometry: { kind: "cylinder", start: [0, 0, 0], end: [0, 0, 0.08], radius_m: 0.01 },
          material: { name: "Steel", color: "#64748B", roughness: 0.4, metalness: 0.8 },
          material_family: "steel",
        },
      },
      occurrence_patterns: [
        {
          pattern_id: "pat_bolts",
          type_id: "bolt_m20",
          kind: "grid",
          count: 100,
          grid: { rows: 10, cols: 10, pitch_x_m: 0.25, pitch_y_m: 0.25 },
          base_transform: { position: [0, 0, 1], rotation_deg: [0, 0, 0], scale: [1, 1, 1] },
        },
      ],
      metadata: { source: "test", frame: "local_enu_meters" },
    };

    const result = buildSandboxMapPrimitives(Cesium, entities, doc, [], 0);

    expect(addedEntities).toHaveLength(0);
    expect(result.instancedDrawCalls).toBe(1);
    expect(result.instancedElementCount).toBe(100);
    expect(result.bounds).not.toBeNull();
    expect(createdPrimitives).toHaveLength(1);
    expect(createdPrimitives[0].releaseGeometryInstances).toBe(true);
    expect(result.pickMetadataMap.size).toBe(100);

    const firstGi = createdPrimitives[0].geometryInstances[0] as { id?: unknown };
    const directResolved = extractCesiumPickPayload(firstGi.id);
    expect(directResolved).not.toBeNull();
    expect(directResolved?.entity).toBeUndefined();
    expect(directResolved?.patternId).toBe("pat_bolts");
    expect(directResolved?.typeId).toBe("bolt_m20");

    const firstKey = Array.from(result.pickMetadataMap.keys())[0];
    const resolved = extractCesiumPickPayload(firstKey, undefined, result.pickMetadataMap);
    expect(resolved).not.toBeNull();
    expect(resolved?.occurrenceId).toBe(firstKey);
  });

  it("picks an exact single bolt in CPU via pickSandboxRay in < 5 ms across 5,000 instances", () => {
    const { Cesium } = makeMinimalCesiumMock();
    const addedEntities: unknown[] = [];
    const entities = {
      add: (e: unknown) => {
        addedEntities.push(e);
        return e;
      },
      values: addedEntities,
    } as unknown as CesiumTypes.EntityCollection;

    const doc: EditableModelDocument = {
      schema_version: 1,
      project_id: 99,
      scenario_id: 1,
      project_type: "building",
      units: "metric",
      origin: { lng: 77.59, lat: 12.97, elevation_m: 0, heading_deg: 0 },
      generator_parameters: {},
      components: [],
      type_definitions: {
        bolt_m20: {
          type_id: "bolt_m20",
          name: "Bolt M20",
          category: "bolts_fasteners",
          geometry: { kind: "cylinder", start: [0, 0, 0], end: [0, 0, 0.08], radius_m: 0.02 },
          material: { name: "Steel", color: "#64748B", roughness: 0.4, metalness: 0.8 },
          material_family: "steel",
        },
      },
      occurrence_patterns: [
        {
          pattern_id: "pat_5k",
          type_id: "bolt_m20",
          kind: "grid",
          count: 5000,
          grid: { rows: 50, cols: 100, pitch_x_m: 0.25, pitch_y_m: 0.25 },
          base_transform: { position: [0, 0, 1], rotation_deg: [0, 0, 0], scale: [1, 1, 1] },
        },
      ],
      metadata: { source: "test", frame: "local_enu_meters" },
    };

    const result = buildSandboxMapPrimitives(Cesium, entities, doc, [], 0);
    expect(result.pickIndex).not.toBeNull();
    expect(result.pickIndex?.count).toBe(5000);

    // Shoot a vertical ray straight down onto bolt (col=42, row=17) -> idx = 17*100 + 42 = 1742
    // Center in local ENU: x = 42 * 0.25 = 10.5, y = 17 * 0.25 = 4.25, z = 1.04
    const targetX = 42 * 0.25;
    const targetY = 17 * 0.25;
    const t0 = performance.now();
    const hit = pickSandboxRay(
      Cesium,
      { origin: { x: targetX, y: targetY, z: 20 }, direction: { x: 0, y: 0, z: -1 } },
      result.pickIndex!,
    );
    const dt = performance.now() - t0;

    expect(hit).not.toBeNull();
    expect(hit?.payload.patternId).toBe("pat_5k");
    expect(hit?.payload.occurrenceId).toBe("occ::pat_5k::1742");
    expect(dt).toBeLessThan(5);

    // Visibility filter skips hidden components cleanly
    const hiddenMiss = pickSandboxRay(
      Cesium,
      { origin: { x: targetX, y: targetY, z: 20 }, direction: { x: 0, y: 0, z: -1 } },
      result.pickIndex!,
      () => false,
    );
    expect(hiddenMiss).toBeNull();
  });

  it("merges > 256 bulk instances into typed-array chunk Primitives with per-vertex RGBA color instead of 50k GeometryInstances", () => {
    const { Cesium, createdPrimitives } = makeMinimalCesiumMock();
    const addedEntities: unknown[] = [];
    const entities = {
      add: (e: unknown) => {
        addedEntities.push(e);
        return e;
      },
      values: addedEntities,
    } as unknown as CesiumTypes.EntityCollection;

    const doc: EditableModelDocument = {
      schema_version: 1,
      project_id: 101,
      scenario_id: 1,
      project_type: "building",
      units: "metric",
      origin: { lng: 77, lat: 12, elevation_m: 0, heading_deg: 0 },
      generator_parameters: {},
      components: [],
      type_definitions: {
        bolt_m20: {
          type_id: "bolt_m20",
          name: "M20 Bolt",
          category: "bolts_fasteners",
          geometry: { kind: "cylinder", start: [0, 0, 0], end: [0, 0, 0.08], radius_m: 0.02 },
          material: { name: "Steel", color: "#64748B", roughness: 0.4, metalness: 0.8 },
          material_family: "steel",
        },
      },
      occurrence_patterns: [
        {
          pattern_id: "pat_1k",
          type_id: "bolt_m20",
          kind: "grid",
          count: 1000,
          grid: { rows: 20, cols: 50, pitch_x_m: 0.25, pitch_y_m: 0.25 },
          base_transform: { position: [0, 0, 1], rotation_deg: [0, 0, 0], scale: [1, 1, 1] },
        },
      ],
      metadata: { source: "test", frame: "local_enu_meters" },
    };

    const result = buildSandboxMapPrimitives(Cesium, entities, doc, [], 0);
    expect(addedEntities).toHaveLength(0);
    expect(result.instancedElementCount).toBe(1000);
    expect(result.instancedDrawCalls).toBe(1);
    expect(createdPrimitives).toHaveLength(1);
    expect(createdPrimitives[0].geometryInstances).toHaveLength(1);
    expect(createdPrimitives[0].prim._struvoMergedChunk).toBe(true);
    expect(createdPrimitives[0].prim.shadows).toBe(Cesium.ShadowMode.DISABLED);
    const colorAttr = createdPrimitives[0].geometryInstances[0]?.geometry?.attributes?.color;
    expect(colorAttr?.componentDatatype).toBe("UNSIGNED_BYTE");
    expect(colorAttr?.normalize).toBe(true);
    expect((colorAttr?.values as Uint8Array)?.length).toBeGreaterThan(1000 * 4);
  });
});
