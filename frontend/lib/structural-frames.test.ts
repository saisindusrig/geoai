import { describe, expect, it } from "vitest";
import { estimateDocument } from "./editable-model";
import { buildStructuralComponent, STRUCTURAL_CATALOG_ITEMS, STRUCTURAL_FAMILIES } from "./structural-catalog";
import { computeStructuralSectionProperties } from "./universal-component";

describe("Plan 04 Structural Catalog, Section Math & Impact Rollup", () => {
  it("loads all 4 structural families and 16 catalog items with exact section math", () => {
    expect(STRUCTURAL_FAMILIES).toHaveLength(4);
    expect(STRUCTURAL_CATALOG_ITEMS).toHaveLength(16);

    const beam = buildStructuralComponent({
      catalogId: "str_steel_i_section",
      componentId: "b1",
      variantId: "ISMB-400",
    });
    expect(beam.universal).toBeDefined();
    const sec = computeStructuralSectionProperties(beam.universal!.geometry);
    // ISMB-400 approx I-section area = 2*(140*16) + (400-32)*8.9 = 4480 + 3275.2 = 7755.2 mm2 = 0.0077552 m2
    expect(sec.A_m2).toBeCloseTo(0.0077552, 5);
    expect(beam.universal!.quantities.mass_kg).toBeCloseTo(0.0077552 * 8.0 * 7850, 1);

    const glulam = buildStructuralComponent({
      catalogId: "str_timber_glulam",
      componentId: "g1",
      variantId: "GL28H-200X640",
    });
    expect(glulam.universal?.material.family).toBe("timber");
    // 0.2 * 0.64 * 12.0 = 1.536 m3 -> 768 kg at 500 kg/m3
    expect(glulam.universal?.quantities.volume_m3).toBeCloseTo(1.536, 3);
    expect(glulam.universal?.quantities.mass_kg).toBeCloseTo(768, 1);
  });

  it("accumulates structural concrete, steel, and timber cleanly in estimateDocument", () => {
    const col = buildStructuralComponent({ catalogId: "str_rcc_column", componentId: "c1" });
    const steelBeam = buildStructuralComponent({ catalogId: "str_steel_i_section", componentId: "sb1" });
    const glulam = buildStructuralComponent({ catalogId: "str_timber_glulam", componentId: "gl1" });

    const impact = estimateDocument({
      schema_version: 1,
      project_id: 1,
      scenario_id: 1,
      project_type: "building",
      units: "metric",
      origin: { lng: 0, lat: 0, elevation_m: 0, heading_deg: 0 },
      generator_parameters: {},
      metadata: { source: "test", frame: "local_enu_meters" },
      components: [col, steelBeam, glulam],
    });
    expect(impact).not.toBeNull();
    expect(impact!.quantities.concrete_m3).toBeCloseTo(col.universal!.quantities.volume_m3, 3);
    expect(impact!.quantities.steel_kg).toBeCloseTo(steelBeam.universal!.quantities.mass_kg, 1);
    expect(impact!.total_cost_estimate).toBeGreaterThan(0);
  });
});
