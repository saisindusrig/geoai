import { describe, expect, it } from "vitest";
import { ARCH_CATALOG_ITEMS, ARCH_FAMILIES, buildArchComponent } from "./arch-catalog";
import { estimateDocument } from "./editable-model";
import { resolveComponentDisplayAlpha } from "./sandbox-cesium";
import { buildStructuralComponent } from "./structural-catalog";
import { computeHardwareVolumeAndMass } from "./universal-component";

describe("Plan 05 Architectural Catalog, Net Wall Cutouts & Envelope X-Ray", () => {
  it("loads all 5 families and 18 architectural items and deducts hosted openings cleanly", () => {
    expect(ARCH_FAMILIES).toHaveLength(5);
    expect(ARCH_CATALOG_ITEMS).toHaveLength(18);

    const wall = buildArchComponent({
      catalogId: "arch_masonry_cavity_wall",
      componentId: "w-test",
    });
    expect(wall.universal?.quantities.area_m2).toBeCloseTo(6.0 * 3.45, 2);

    // Attach two hosted windows of 1.8x1.4 m -> net area = 20.7 - 5.04 = 15.66 m2
    const g = { ...wall.universal!.geometry, net_area_m2: null };
    g.hosted_openings = [
      { width_m: 1.8, height_m: 1.4 },
      { width_m: 1.8, height_m: 1.4 },
    ];
    const netCalc = computeHardwareVolumeAndMass(g, 650, 1);
    expect(netCalc.area_m2).toBeCloseTo(15.66, 2);
  });

  it("makes envelope translucent in envelope X-ray mode and avoids counting walls as concrete", () => {
    const cw = buildArchComponent({ catalogId: "arch_curtain_wall", componentId: "cw-1" });
    const col = buildStructuralComponent({ catalogId: "str_rcc_column", componentId: "col-1" });

    expect(resolveComponentDisplayAlpha(cw, false, "envelope")).toBeCloseTo(0.15, 2);
    expect(resolveComponentDisplayAlpha(col, false, "envelope")).toBe(1.0);

    const wall = buildArchComponent({ catalogId: "arch_masonry_cavity_wall", componentId: "w-1" });
    const impact = estimateDocument({
      schema_version: 1,
      project_id: 1,
      scenario_id: 1,
      project_type: "building",
      units: "metric",
      origin: { lng: 0, lat: 0, elevation_m: 0, heading_deg: 0 },
      generator_parameters: {},
      metadata: { source: "test", frame: "local_enu_meters" },
      components: [col, wall, cw],
    });
    expect(impact).not.toBeNull();
    // Concrete only reflects col, NOT masonry wall or curtain wall
    expect(impact!.quantities.concrete_m3).toBeCloseTo(col.universal!.quantities.volume_m3, 3);
  });
});
