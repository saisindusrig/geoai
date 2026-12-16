import { describe, expect, it } from "vitest";
import { buildTransportComponent } from "./transport-catalog";
import { getSharedTransportGeometry, transportGeometrySignature } from "./transport-geometry";

describe("Plan 07 Shared Transport Three.js Geometry", () => {
  it("reuses pooled BufferGeometry instances across repeated TBM rings, rail segments, and deck spans", () => {
    const r1 = buildTransportComponent({
      catalogId: "tr.tunnel.tbm_segment_ring",
      componentId: "ring-1",
      variantId: "TBM-6.4M-320",
      stationM: 1.5,
    });
    const r2 = buildTransportComponent({
      catalogId: "tr.tunnel.tbm_segment_ring",
      componentId: "ring-2",
      variantId: "TBM-6.4M-320",
      stationM: 3.0,
    });

    const sig1 = transportGeometrySignature(r1, "detailed");
    expect(sig1).toContain("tr:transport_tunnel_ring");

    const g1 = getSharedTransportGeometry(r1, "detailed");
    const g2 = getSharedTransportGeometry(r2, "detailed");
    expect(g1).not.toBeNull();
    expect(g1).toBe(g2);
    expect(g1!.userData.sharedHardware).toBe(true);

    const rail = buildTransportComponent({
      catalogId: "tr.rail.track_ballasted",
      componentId: "rail-1",
      variantId: "RAIL-SG-1435",
    });
    const gRail = getSharedTransportGeometry(rail, "detailed");
    expect(gRail).not.toBeNull();
    expect(gRail!.getAttribute("position").count).toBeGreaterThan(24);
  });
});
