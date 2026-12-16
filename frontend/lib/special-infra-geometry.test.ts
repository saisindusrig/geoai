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

  it("builds shared geometries for EOT bridge cranes, radial tainter gates, and marine bollards/fenders", () => {
    const cases: Array<[string, string, string, number, number, number, number]> = [
      ["si.ind.eot_bridge_crane", "EOT-DG-20T-18M", "eot_bridge_crane", 18000, 2200, 3600, 18000],
      ["si.hyd.radial_tainter_gate", "TAINTER-12X10M", "hyd_radial_gate", 12000, 10000, 4200, 4200],
      ["si.mar.mooring_bollard", "BOLLARD-THEAD-100T", "mar_fender_bollard", 680, 620, 680, 680],
    ];
    for (const [catalogId, variant, profile, width_mm, height_mm, thickness_mm, length_mm] of cases) {
      const comp = {
        id: `test-${catalogId}`,
        name: catalogId,
        category: "special_infra",
        material_family: "steel",
        geometry: { kind: "box" as const, size: [length_mm / 1000, width_mm / 1000, height_mm / 1000] as [number, number, number] },
        transform: { position: [0, 0, 0] as [number, number, number], rotation_deg: [0, 0, 0] as [number, number, number], scale: [1, 1, 1] as [number, number, number] },
        material: { name: "Steel", family: "steel", color: "#0EA5E9", roughness: 0.35, metalness: 0.8 },
        universal: {
          identity: { component_id: catalogId, catalog_id: catalogId, family: "special_infra", variant, revision: 1 },
          geometry: { profile, width_mm, height_mm, thickness_mm, length_mm },
        },
      } as unknown as Parameters<typeof getSharedSpecialInfraGeometry>[0];
      const sig = specialInfraGeometrySignature(comp, "detailed");
      expect(sig).toContain(`si:${profile}`);
      const geom = getSharedSpecialInfraGeometry(comp, "detailed");
      expect(geom).not.toBeNull();
      expect(geom!.getAttribute("position").count).toBeGreaterThan(24);
    }
  });
});
