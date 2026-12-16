import { afterEach, describe, expect, it } from "vitest";
import { buildGeotechComponent } from "./geotech-catalog";
import {
  clearGeotechGeometryCache,
  getGeotechGeometryCacheStats,
  getSharedGeotechGeometry,
} from "./geotech-geometry";
import { componentObject, releaseComponentObject } from "./sandbox-geometry";

afterEach(() => {
  clearGeotechGeometryCache();
});

describe("geotech-geometry shared GPU buffers", () => {
  it("reuses identical BufferGeometry across repeated piles and protects cache on release", () => {
    const p1 = buildGeotechComponent({
      catalogId: "geo.deep.pile",
      componentId: "pile-1",
      variantId: "BORED-D600-15M",
      positionM: [-1, 0, -7.5],
    });
    const p2 = buildGeotechComponent({
      catalogId: "geo.deep.pile",
      componentId: "pile-2",
      variantId: "BORED-D600-15M",
      positionM: [1, 0, -7.5],
    });

    const obj1 = componentObject(p1, { detail: "detailed" });
    const obj2 = componentObject(p2, { detail: "detailed" });
    const m1 = obj1.children[0] as import("three").Mesh;
    const m2 = obj2.children[0] as import("three").Mesh;

    expect(m1.geometry).toBe(m2.geometry);
    expect(m1.geometry.userData.sharedHardware).toBe(true);

    releaseComponentObject(obj1);
    expect(getGeotechGeometryCacheStats().cachedGeometries).toBe(1);
    releaseComponentObject(obj2);
  });

  it("builds tapered frustums and DEM elevation terrain meshes", () => {
    const sloped = buildGeotechComponent({
      catalogId: "geo.shallow.pad_footing",
      componentId: "sf-1",
      variantId: "PAD-SLOPED-2.4x2.4",
    });
    const detailed = getSharedGeotechGeometry(sloped, "detailed")!;
    const simplified = getSharedGeotechGeometry(sloped, "simplified")!;
    expect(detailed).not.toBe(simplified);

    const terrain = buildGeotechComponent({
      catalogId: "geo.terrain.surface",
      componentId: "ter-1",
      variantId: "EXISTING-20x20",
      elevationGrid: [
        [0, 0.5, 1],
        [0.2, 0.8, 1.2],
        [0.4, 1.0, 1.5],
      ],
    });
    const tGeom = getSharedGeotechGeometry(terrain, "detailed")!;
    expect(tGeom.getAttribute("position").count).toBeGreaterThan(0);
  });
});
