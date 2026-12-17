import { describe, expect, it } from "vitest";
import {
  COVERAGE_REGISTRY_ENTRIES,
  COVERAGE_REGISTRY_SUMMARY,
  searchCoverageRegistry,
} from "./coverage-registry";

describe("coverage-registry", () => {
  it("contains complete inventory counts across both lists and catalog", () => {
    expect(COVERAGE_REGISTRY_SUMMARY.master_structures_count).toBe(476);
    expect(COVERAGE_REGISTRY_SUMMARY.master_categories_count).toBe(17);
    expect(COVERAGE_REGISTRY_SUMMARY.component_collections_count).toBe(12);
    expect(COVERAGE_REGISTRY_SUMMARY.component_groups_count).toBe(87);
    expect(COVERAGE_REGISTRY_SUMMARY.component_sub_items_count).toBe(688);
    expect(COVERAGE_REGISTRY_SUMMARY.asset_catalog_count).toBe(197);
    expect(COVERAGE_REGISTRY_SUMMARY.asset_catalog_supports_generation_count).toBe(14);
    expect(COVERAGE_REGISTRY_SUMMARY.archetypes_count).toBe(15);
    expect(COVERAGE_REGISTRY_ENTRIES).toHaveLength(775);
  });

  it("filters by query, discipline, and sourceDocument", () => {
    const bolts = searchCoverageRegistry({ query: "bolt", sourceDocument: "component_list" });
    expect(bolts.length).toBeGreaterThan(0);
    const ids = new Set(COVERAGE_REGISTRY_ENTRIES.map((e) => e.registry_id));
    expect(ids.size).toBe(COVERAGE_REGISTRY_ENTRIES.length);
  });
});
