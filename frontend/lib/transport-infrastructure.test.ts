import { describe, expect, it } from "vitest";
import {
  buildTransportComponent,
  getTransportCatalogItem,
  TRANSPORT_CATALOG_ITEMS,
  TRANSPORT_FAMILIES,
} from "./transport-catalog";
import { computeHardwareVolumeAndMass } from "./universal-component";

describe("Plan 07 Transport Catalog & Universal Quantities", () => {
  it("loads all 5 Plan 07 transport families and catalog variants", () => {
    expect(TRANSPORT_FAMILIES.map((f) => f.id)).toEqual([
      "bridges",
      "roads",
      "railways",
      "tunnels",
      "aviation",
    ]);
    expect(TRANSPORT_CATALOG_ITEMS.length).toBeGreaterThanOrEqual(20);
  });

  it("builds valid universal transport components with computed volume and mass", () => {
    const tbmEntry = getTransportCatalogItem("tr.tunnel.tbm_segment_ring");
    expect(tbmEntry).toBeDefined();
    const ring = buildTransportComponent({
      catalogId: "tr.tunnel.tbm_segment_ring",
      componentId: "tun-ring-test-1",
      variantId: "TBM-6.4M-320",
      stationM: 24.0,
    });
    expect(ring.universal?.bim.ifc_entity).toBe("IfcWall");
    expect(ring.universal?.geometry.station_m).toBe(24.0);
    expect(ring.universal?.quantities.volume_m3).toBeGreaterThan(5.0);
    expect(ring.universal?.quantities.mass_kg).toBeGreaterThan(10000);

    // Closed-form annular check for TBM ring: pi * (3.2^2 - 2.88^2) * 1.5 = 9.165 m3
    const qty = computeHardwareVolumeAndMass(ring.universal!.geometry, 2450, 1);
    const expectedVol = Math.PI * (3.2 ** 2 - 2.88 ** 2) * 1.5;
    expect(qty.volume_m3).toBeCloseTo(expectedVol, 2);
  });
});
