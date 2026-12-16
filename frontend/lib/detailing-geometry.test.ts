import { afterEach, describe, expect, it } from "vitest";
import { buildDetailingComponent } from "./detailing-catalog";
import {
  clearDetailingGeometryCache,
  getDetailingGeometryCacheStats,
  getSharedDetailingGeometry,
} from "./detailing-geometry";
import { componentObject, releaseComponentObject } from "./sandbox-geometry";
import { formatToolBadgeLabel } from "./assistant-presentation";

afterEach(() => {
  clearDetailingGeometryCache();
});

describe("detailing-geometry shared GPU buffers", () => {
  it("reuses identical BufferGeometry across repeated stirrups and protects cache on release", () => {
    const stirrupLoop: [number, number, number][] = [
      [0, -0.14, -0.25],
      [0, 0.14, -0.25],
      [0, 0.14, 0.25],
      [0, -0.14, 0.25],
      [0, -0.14, -0.25],
    ];
    const s1 = buildDetailingComponent({
      catalogId: "det.rebar.stirrup_closed",
      componentId: "st-1",
      variantId: "T10-280x500",
      positionM: [-1.0, 0, 1.5],
      centerlineM: stirrupLoop,
    });
    const s2 = buildDetailingComponent({
      catalogId: "det.rebar.stirrup_closed",
      componentId: "st-2",
      variantId: "T10-280x500",
      positionM: [1.0, 0, 1.5],
      centerlineM: stirrupLoop,
    });

    const obj1 = componentObject(s1, { detail: "detailed" });
    const obj2 = componentObject(s2, { detail: "detailed" });
    const m1 = obj1.children[0] as import("three").Mesh;
    const m2 = obj2.children[0] as import("three").Mesh;

    expect(m1.geometry).toBe(m2.geometry);
    expect(m1.geometry.userData.sharedHardware).toBe(true);

    releaseComponentObject(obj1);
    expect(getDetailingGeometryCacheStats().cachedGeometries).toBe(1);
    releaseComponentObject(obj2);
  });

  it("distinguishes detailed vs simplified detailing geometry resolution", () => {
    const bar = buildDetailingComponent({
      catalogId: "det.pt.duct",
      componentId: "duct-1",
      variantId: "RND-85",
      centerlineM: [
        [-4, 0, 0],
        [0, 0, -0.35],
        [4, 0, 0],
      ],
    });
    const detailed = getSharedDetailingGeometry(bar, "detailed")!;
    const simplified = getSharedDetailingGeometry(bar, "simplified")!;
    expect(detailed).not.toBe(simplified);
    expect(detailed.getAttribute("position").count).toBeGreaterThan(
      simplified.getAttribute("position").count,
    );
  });

  it("renders all expanded bent rebar, stirrup, crosstie, diamond hoop & WWF shapes", () => {
    const samples = [
      ["det.rebar.u_hairpin", "U12-300x600"],
      ["det.rebar.cranked_shear", "CR16-2400x350"],
      ["det.rebar.crosstie_seismic", "CT10-350"],
      ["det.rebar.double_stirrup", "DIA10-350x350"],
      ["det.rebar.dowels_starter", "DW20-1500x400"],
      ["det.rebar.wwf_mesh", "B503-8@100x200"],
    ] as const;

    for (const [catalogId, variantId] of samples) {
      const comp = buildDetailingComponent({
        catalogId,
        componentId: `test-${catalogId}`,
        variantId,
      });
      const geom = getSharedDetailingGeometry(comp, "detailed");
      expect(geom).not.toBeNull();
      expect(geom!.getAttribute("position").count).toBeGreaterThan(24);
    }
  });

  it("preserves thin Ø10 stirrup radius in batched X-Ray rebar cages without inflating to 24 mm", () => {
    const cage = buildDetailingComponent({
      catalogId: "det.rebar.longitudinal",
      componentId: "mock-cage",
      variantId: "T20",
    });
    delete cage.universal;
    cage.category = "rebar_cages";
    cage.layer_group = "rebar_cages";
    cage.metadata = {
      batched_segments: [
        { kind: "cylinder", start: [0, 0, 0], end: [0, 0, 1], radius_m: 0.005 },
      ],
    };
    const obj = componentObject(cage, { detail: "detailed" });
    const mesh = obj.children[0] as import("three").Mesh;
    mesh.geometry.computeBoundingBox();
    const bb = mesh.geometry.boundingBox!;
    const widthX = bb.max.x - bb.min.x;
    expect(widthX).toBeLessThan(0.015);
    releaseComponentObject(obj);
  });

  it("formats Assistant Universal Library & reinforcement audit labels", () => {
    expect(formatToolBadgeLabel("search_universal_library")).toContain("Universal Component Library");
    expect(formatToolBadgeLabel("insert_universal_component")).toContain("Universal Library");
    expect(formatToolBadgeLabel("explode_rebar_cage")).toContain("Exploded");
    expect(formatToolBadgeLabel("audit_reinforcement")).toContain("BBS");
  });
});
