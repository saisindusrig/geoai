import * as THREE from "three";
import { describe, expect, it } from "vitest";
import { buildMandrelSweptTube } from "./cad-math-utils";
import { buildDetailingComponent, clientAuditBbsAndClearance } from "./detailing-catalog";
import { detailingGeometrySignature, getSharedDetailingGeometry } from "./detailing-geometry";

describe("detailing-geometry local coordinate frame & circular mandrel arc sweeps", () => {
  it("does not subtract transform.position from det.* local centerline_m coordinates", () => {
    const comp = buildDetailingComponent({
      catalogId: "det.rebar.longitudinal",
      componentId: "det.rebar.longitudinal:remote-01",
      variantId: "T20",
      positionM: [12.5, -4.0, 3.2],
      centerlineM: [
        [-1.5, 0.0, 0.0],
        [1.5, 0.0, 0.0],
      ],
      barMark: "B-101",
    });

    const geom = getSharedDetailingGeometry(comp, "detailed");
    expect(geom).not.toBeNull();
    geom!.computeBoundingBox();
    const bb = geom!.boundingBox!;
    const center = new THREE.Vector3();
    bb.getCenter(center);

    // Local coordinates centered around [0, 0, 0], NOT shifted by -[12.5, -4, 3.2]
    expect(Math.abs(center.x)).toBeLessThan(0.1);
    expect(Math.abs(center.y)).toBeLessThan(0.1);
    expect(Math.abs(center.z)).toBeLessThan(0.1);
    expect(bb.max.x - bb.min.x).toBeGreaterThan(2.9);
  });

  it("generates smooth circular-arc swept mandrel tube for L-bars and updates signature on mandrel change", () => {
    const pts: [number, number, number][] = [
      [0, 0, 0],
      [1.0, 0, 0],
      [1.0, 0, 0.35],
    ];
    const tube = buildMandrelSweptTube(pts, 0.01, 0.05, 8);
    expect(tube.getAttribute("position").count).toBeGreaterThan(50);

    const compA = buildDetailingComponent({
      catalogId: "det.rebar.bent_l_u",
      componentId: "det.rebar.bent_l_u:1",
      variantId: "L-16",
      mandrelFactor: 4,
    });
    const compB = buildDetailingComponent({
      catalogId: "det.rebar.bent_l_u",
      componentId: "det.rebar.bent_l_u:1",
      variantId: "L-16",
      mandrelFactor: 7,
    });
    expect(detailingGeometrySignature(compA, "detailed")).not.toBe(
      detailingGeometrySignature(compB, "detailed"),
    );
  });

  it("summarizes both individual det.* bars and full-structure hybrid reinforcement_model cages without double-counting", () => {
    const bar = buildDetailingComponent({
      catalogId: "det.rebar.longitudinal",
      componentId: "b1",
      variantId: "T20",
      barMark: "BM-01",
      centerlineM: [
        [-2.0, 0, 0],
        [2.0, 0, 0],
      ],
    });
    const hybridCage = {
      ...bar,
      id: "col_rebar_f1_0_0",
      universal: undefined,
      metadata: {
        reinforcement_model: {
          member_id: "col_rebar_f1_0_0",
          member_type: "column",
          code_profile_id: "IN_IS456_2000_IS13920_2016",
          cover_by_face: { left_mm: 40 },
          design_intent: { missing_design_inputs: ["APPROVED_DESIGN_FORCES_OR_AST"] },
          bars: [
            {
              bar_id: "c1",
              bar_mark: "M-01",
              bar_role: "longitudinal_column",
              diameter_mm: 20,
              shape_code: "00",
              steel_grade: "Fe500D",
              cutting_length_mm: 3500,
              weight_kg: 8.63,
              count: 4,
              zone_tag: "general",
            },
          ],
        },
      },
    };
    const audit = clientAuditBbsAndClearance([bar, hybridCage]);
    expect(audit.rows.length).toBe(2);
    expect(audit.hybridMembers.length).toBe(1);
    expect(audit.totalBars).toBe(5);
    expect(audit.totalRebarKg).toBeGreaterThan(34);
  });
});
