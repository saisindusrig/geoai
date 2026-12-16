import { describe, expect, it } from "vitest";
import {
  buildSpecialInfraComponent,
  getSpecialInfraCatalogItem,
  SPECIAL_INFRA_CATALOG_ITEMS,
  SPECIAL_INFRA_FAMILIES,
} from "./special-infra-catalog";

describe("Plan 08 Special Infra Catalog & Universal Quantities", () => {
  it("loads all 5 Plan 08 families and specialized catalog items", () => {
    expect(SPECIAL_INFRA_FAMILIES.map((f) => f.id)).toEqual([
      "dams_hydraulic",
      "water_env",
      "marine",
      "industrial",
      "energy_telecom",
    ]);
    expect(SPECIAL_INFRA_CATALOG_ITEMS.length).toBeGreaterThanOrEqual(17);
  });

  it("builds valid gravity dam and wind turbine components with closed-form volume", () => {
    const damEntry = getSpecialInfraCatalogItem("si.hyd.gravity_dam_monolith");
    expect(damEntry).toBeDefined();
    const mono = buildSpecialInfraComponent({
      catalogId: "si.hyd.gravity_dam_monolith",
      componentId: "hyd-dam-test-1",
      variantId: "DAM-GRAV-30H",
    });
    // Trapezoidal cross section: 0.5 * (5 + 22) * 30 * 15 = 6075 m3
    expect(mono.universal?.quantities.volume_m3).toBeCloseTo(6075, 1);

    const wtg = buildSpecialInfraComponent({
      catalogId: "si.eng.wind_turbine",
      componentId: "eng-wtg-test-1",
      variantId: "WTG-4.2MW-105H",
    });
    expect(wtg.universal?.bim.ifc_entity).toBe("IfcTower");
    expect(wtg.universal?.quantities.mass_kg).toBeGreaterThan(100000);
  });
});
