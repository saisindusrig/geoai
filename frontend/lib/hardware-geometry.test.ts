import { afterEach, describe, expect, it } from "vitest";
import { buildHardwareComponent } from "./hardware-catalog";
import { generateBoltedPlateAssembly } from "./hardware-assemblies";
import {
  clearHardwareGeometryCache,
  getHardwareGeometryCacheStats,
  getSharedHardwareGeometry,
} from "./hardware-geometry";
import { componentObject, releaseComponentObject } from "./sandbox-geometry";
import { engineeringSnapTargets } from "./engineering-snap";
import type { EditableModelDocument } from "./types";

afterEach(() => {
  clearHardwareGeometryCache();
});

describe("hardware-geometry sharing & snap integration", () => {
  it("reuses identical BufferGeometry buffers across repeated fasteners", () => {
    const asm = generateBoltedPlateAssembly({
      assemblyId: "asm-gpu",
      plateVariantId: "300x300x16-2x2",
      boltVariantId: "M20x70-10.9",
    });
    const bolts = asm.components.filter((c) => c.universal?.construction.assembly_role === "bolt");
    expect(bolts).toHaveLength(4);

    const g0 = componentObject(bolts[0], { detail: "detailed" });
    const g1 = componentObject(bolts[1], { detail: "detailed" });
    const m0 = g0.children[0] as import("three").Mesh;
    const m1 = g1.children[0] as import("three").Mesh;

    expect(m0.geometry).toBe(m1.geometry);
    expect(m0.geometry.userData.sharedHardware).toBe(true);

    // Release one object and ensure shared geometry remains intact for sibling
    releaseComponentObject(g0);
    expect(getHardwareGeometryCacheStats().cachedGeometries).toBe(1);
    releaseComponentObject(g1);
  });

  it("provides distinct detailed and simplified cached geometries", () => {
    const bolt = buildHardwareComponent({
      catalogId: "hw.bolt.hsfg_hex",
      componentId: "b-lod",
      variantId: "M20x70-10.9",
    });
    const detailed = getSharedHardwareGeometry(bolt, "detailed")!;
    const simplified = getSharedHardwareGeometry(bolt, "simplified")!;
    expect(detailed).not.toBe(simplified);
    expect(detailed.getAttribute("position").count).toBeGreaterThan(
      simplified.getAttribute("position").count,
    );
  });

  it("exposes world-transformed universal snap_points in engineeringSnapTargets", () => {
    const plate = buildHardwareComponent({
      catalogId: "hw.plate.structural",
      componentId: "plate-snap-1",
      variantId: "300x300x16-2x2",
      positionM: [10, 20, 5],
    });
    const doc: EditableModelDocument = {
      schema_version: 1,
      project_id: 1,
      scenario_id: 1,
      project_type: "building",
      units: "metric",
      origin: { lng: 0, lat: 0, elevation_m: 0, heading_deg: 0 },
      generator_parameters: {},
      metadata: { source: "test", frame: "local_enu_meters" },
      components: [plate],
    };
    const targets = engineeringSnapTargets(doc, []);
    const holeSnap = targets.find((t) => t.name.includes("Hole R1C1 Top"));
    expect(holeSnap).toBeDefined();
    expect(holeSnap!.point.x).toBeGreaterThan(9.5);
    expect(holeSnap!.point.y).toBeGreaterThan(19.5);
    expect(holeSnap!.point.z).toBeGreaterThan(5.0);
  });
});
