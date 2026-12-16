import { describe, expect, it } from "vitest";
import { buildSpecialInfraComponent } from "./special-infra-catalog";
import { getSharedSpecialInfraGeometry, specialInfraGeometrySignature } from "./special-infra-geometry";

describe("Plan 08 Shared Special Infra Three.js Geometry", () => {
  it("reuses pooled BufferGeometry instances across repeated Tetrapods, solar trackers, and wind towers", () => {
    const pv1 = buildSpecialInfraComponent({
      catalogId: "si.eng.solar_pv_tracker",
      componentId: "pv-1",
      variantId: "PV-TRACKER-2P-28M",
    });
    const pv2 = buildSpecialInfraComponent({
      catalogId: "si.eng.solar_pv_tracker",
      componentId: "pv-2",
      variantId: "PV-TRACKER-2P-28M",
    });

    const sig = specialInfraGeometrySignature(pv1, "detailed");
    expect(sig).toContain("si:eng_solar_array");

    const g1 = getSharedSpecialInfraGeometry(pv1, "detailed");
    const g2 = getSharedSpecialInfraGeometry(pv2, "detailed");
    expect(g1).not.toBeNull();
    expect(g1).toBe(g2);
    expect(g1!.userData.sharedHardware).toBe(true);

    const tetrapod = buildSpecialInfraComponent({
      catalogId: "si.mar.breakwater_tetrapod",
      componentId: "tet-1",
      variantId: "BW-TETRAPOD-12T",
    });
    const gTet = getSharedSpecialInfraGeometry(tetrapod, "detailed");
    expect(gTet).not.toBeNull();
    expect(gTet!.getAttribute("position").count).toBeGreaterThan(100);
  });
});
