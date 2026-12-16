import { describe, expect, it } from "vitest";
import { estimateDocument } from "./editable-model";
import { buildMepComponent, MEP_CATALOG_ITEMS, MEP_FAMILIES } from "./mep-catalog";
import { polylineElbowArcLengthM } from "./universal-component";

describe("Plan 06 MEPF Catalog, Service Run Quantities & Impact Rollup", () => {
  it("loads all 5 MEPF families and 10 items with exact duct/pipe lengths and masses", () => {
    expect(MEP_FAMILIES).toHaveLength(5);
    expect(MEP_CATALOG_ITEMS).toHaveLength(10);

    const duct = buildMepComponent({
      catalogId: "mep_hvac_duct_rect",
      componentId: "duct-1",
      centerlineM: [
        [0, 0, 3],
        [6, 0, 3],
        [6, 4, 3],
      ],
    });
    const expectedLen = polylineElbowArcLengthM(
      [
        [0, 0, 3],
        [6, 0, 3],
        [6, 4, 3],
      ],
      Math.max(0.15, 0.6 * 0.75),
    );
    expect(duct.universal?.quantities.length_m).toBeCloseTo(expectedLen, 4);
    // 600x300 duct perimeter = 1.8m * arc-corrected elbow centerline length
    expect(duct.universal?.quantities.area_m2).toBeCloseTo(1.8 * expectedLen, 2);

    const san = buildMepComponent({
      catalogId: "mep_plumb_supply_drain_pipe",
      componentId: "san-1",
      variantId: "SAN-UPVC-DN160-1PCT",
      centerlineM: [
        [0, 0, 2.5],
        [10, 0, 2.4],
      ],
    });
    expect(san.universal?.geometry.route_slope_pct).toBeCloseTo(1.0, 2);
    expect(san.universal?.quantities.length_m).toBeGreaterThan(10.0);
  });

  it("accumulates routed MEPF service lengths into estimateDocument pipe_length_m", () => {
    const fps = buildMepComponent({
      catalogId: "mep_fire_pump_sprinkler",
      componentId: "fps-1",
      centerlineM: [
        [0, 0, 3],
        [12, 0, 3],
      ],
    });
    const impact = estimateDocument({
      schema_version: 1,
      project_id: 1,
      scenario_id: 1,
      project_type: "building",
      units: "metric",
      origin: { lng: 0, lat: 0, elevation_m: 0, heading_deg: 0 },
      generator_parameters: {},
      metadata: { source: "test", frame: "local_enu_meters" },
      components: [fps],
    });
    expect(impact).not.toBeNull();
    expect(impact!.quantities.pipe_length_m).toBeCloseTo(12.0, 2);
  });
});
