import { describe, expect, it } from "vitest";
import {
  buildDetailingComponent,
  clientAuditBbsAndClearance,
  DETAILING_CATALOG_ITEMS,
  DETAILING_FAMILIES,
} from "./detailing-catalog";
import { computeBarCutLengthM } from "./universal-component";
import { estimateDocument } from "./editable-model";
import type { EditableModelDocument } from "./types";

describe("detailing-catalog & BBS math", () => {
  it("exposes all 6 Collection 2 detailing families and 19 SKUs including expanded rebar/stirrup shapes", () => {
    expect(DETAILING_FAMILIES).toHaveLength(6);
    expect(DETAILING_CATALOG_ITEMS).toHaveLength(19);
    const ids = new Set(DETAILING_CATALOG_ITEMS.map((item) => item.catalog_id));
    expect(ids.has("det.rebar.u_hairpin")).toBe(true);
    expect(ids.has("det.rebar.cranked_shear")).toBe(true);
    expect(ids.has("det.rebar.crosstie_seismic")).toBe(true);
    expect(ids.has("det.rebar.double_stirrup")).toBe(true);
    expect(ids.has("det.rebar.dowels_starter")).toBe(true);
  });

  it("computes IS 2502 bend deductions accurately on 90-deg bent bars and client BBS rollup", () => {
    const lBar = buildDetailingComponent({
      catalogId: "det.rebar.bent_l_u",
      componentId: "lbar-1",
      variantId: "L16-1200x400",
      centerlineM: [
        [0, 0, 0.5],
        [0, 0, 0],
        [1.5, 0, 0],
      ],
      barMark: "B-01",
      count: 4,
    });
    // Legs = 2.000m, minus 1 * 16mm 90-deg bend deduction = 1.984m
    expect(computeBarCutLengthM(lBar.universal!.geometry)).toBeCloseTo(1.984, 3);

    const ptTendon = buildDetailingComponent({
      catalogId: "det.pt.strand_tendon",
      componentId: "pt-1",
      variantId: "12S15.7",
      centerlineM: [
        [-10, 0, 0],
        [0, 0, -0.45],
        [10, 0, 0],
      ],
    });
    const coupler = buildDetailingComponent({
      catalogId: "det.splice.mechanical_coupler",
      componentId: "cpl-1",
      variantId: "CPL-T20",
      count: 6,
    });

    const summary = clientAuditBbsAndClearance([lBar, ptTendon, coupler]);
    expect(summary.totalBars).toBe(4);
    expect(summary.totalRebarKg).toBeGreaterThan(12);
    expect(summary.ptCount).toBe(1);
    expect(summary.couplerCount).toBe(6);

    const doc: EditableModelDocument = {
      schema_version: 1,
      project_id: 1,
      scenario_id: 1,
      project_type: "building",
      units: "metric",
      origin: { lng: 0, lat: 0, elevation_m: 0, heading_deg: 0 },
      generator_parameters: {},
      metadata: { source: "test", frame: "local_enu_meters" },
      components: [lBar],
    };
    const impact = estimateDocument(doc);
    expect(impact?.quantities.rebar_kg).toBeCloseTo(lBar.universal!.quantities.mass_kg, 2);
  });
});
