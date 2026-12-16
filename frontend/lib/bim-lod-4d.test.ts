import { describe, expect, it } from "vitest";
import {
  evaluateComponent4DState,
  setComponentsRenderResolution,
  summarizeLodDistribution,
} from "./bim-lod-4d";
import {
  buildTempWorkComponent,
  TEMP_WORKS_CATALOG_ITEMS,
  TEMP_WORKS_FAMILIES,
} from "./temp-works-catalog";

describe("Plan 09 BIM LOD 2025, Viewport Resolution & 4D Temp Works", () => {
  it("loads Collection 8 Temporary Works catalog with install and removal days", () => {
    expect(TEMP_WORKS_FAMILIES.map((f) => f.id)).toEqual([
      "temp_formwork",
      "temp_scaffolding",
      "temp_site_plant",
    ]);
    expect(TEMP_WORKS_CATALOG_ITEMS.length).toBeGreaterThanOrEqual(3);

    const formwork = buildTempWorkComponent({
      catalogId: "tw.formwork.mivan_wall_panel",
      componentId: "tw-mivan-1",
      variantId: "MIVAN-2400x600",
    });
    expect(evaluateComponent4DState(formwork, 5)).toBe("pending");
    expect(evaluateComponent4DState(formwork, 18)).toBe("active");
    expect(evaluateComponent4DState(formwork, 40)).toBe("stripped");
  });

  it("preserves achieved LOD and engineering quantities when viewport render resolution changes", () => {
    const fw = buildTempWorkComponent({
      catalogId: "tw.plant.tower_crane_shoring",
      componentId: "tw-crane-1",
      variantId: "CRANE-TOWER-42H",
    });
    fw.universal!.bim.achieved_lod = 500;
    const before = summarizeLodDistribution([fw]);

    const simplified = setComponentsRenderResolution([fw], "simplified");
    const after = summarizeLodDistribution(simplified);

    expect(simplified[0].universal?.bim.render_resolution).toBe("simplified");
    expect(after.verifiedLod500Count).toBe(1);
    expect(after.totalVolumeM3).toBe(before.totalVolumeM3);
    expect(after.totalMassKg).toBe(before.totalMassKg);
  });
});
