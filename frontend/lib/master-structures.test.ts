import { describe, expect, it } from "vitest";
import {
  MASTER_STRUCTURE_CATEGORIES,
  MASTER_STRUCTURE_ITEMS,
  MASTER_STRUCTURE_TOTAL,
  searchMasterStructures,
} from "./master-structures";

describe("Plan 10 Master Structure Assembly Catalog (476 Entries / 17 Categories)", () => {
  it("loads all 476 entries across all 17 categories", () => {
    expect(MASTER_STRUCTURE_TOTAL).toBe(476);
    expect(MASTER_STRUCTURE_CATEGORIES.length).toBe(17);
    expect(MASTER_STRUCTURE_ITEMS.length).toBe(476);
    expect(MASTER_STRUCTURE_ITEMS.every((it) => it.implementation_status !== "missing_component")).toBe(true);
  });

  it("filters accurately by category number and search query", () => {
    const bridges = searchMasterStructures({ categoryNumber: 6, query: "cable" });
    expect(bridges.length).toBeGreaterThanOrEqual(1);
    expect(bridges.every((b) => b.category_number === 6)).toBe(true);

    const sports = searchMasterStructures({ categoryNumber: 4 });
    expect(sports.length).toBe(21);
  });
});
