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

  it("builds shared geometries for LOD 350 bridge bearings, finger joints, masts, turnouts, jet fans, and aerobridges", () => {
    const cases: Array<[string, string, string, number, number, number, number]> = [
      ["tr.bridge.pot_bearing", "POT-FIXED-3000KN", "bridge_pot_bearing", 760, 210, 760, 760],
      ["tr.bridge.modular_finger_joint", "FINGER-160MM-12M", "bridge_finger_joint", 12000, 220, 920, 920],
      ["tr.bridge.twin_arm_light_mast", "MAST-TWIN-12M", "bridge_light_mast", 3400, 12000, 360, 3400],
      ["tr.rail.turnout_frog", "TURNOUT-1IN12-60E1", "rail_turnout_frog", 3600, 220, 3600, 12000],
      ["tr.tunnel.jet_fan_assembly", "JETFAN-DN1120-37KW", "tunnel_jet_fan", 1320, 1320, 1320, 3800],
      ["tr.aviation.aerobridge", "PBB-TELESCOPIC-28M", "aviation_aerobridge", 2600, 5200, 2600, 18000],
    ];
    for (const [catalogId, variant, profile, width_mm, height_mm, thickness_mm, length_mm] of cases) {
      const comp = {
        id: `test-${catalogId}`,
        name: catalogId,
        category: "transport",
        material_family: "steel",
        geometry: { kind: "box" as const, size: [length_mm / 1000, width_mm / 1000, height_mm / 1000] as [number, number, number] },
        transform: { position: [0, 0, 0] as [number, number, number], rotation_deg: [0, 0, 0] as [number, number, number], scale: [1, 1, 1] as [number, number, number] },
        material: { name: "Steel", family: "steel", color: "#64748B", roughness: 0.35, metalness: 0.8 },
        universal: {
          identity: { component_id: catalogId, catalog_id: catalogId, family: "transport", variant, revision: 1 },
          geometry: { profile, width_mm, height_mm, thickness_mm, length_mm },
        },
      } as unknown as Parameters<typeof getSharedTransportGeometry>[0];
      const sig = transportGeometrySignature(comp, "detailed");
      expect(sig).toContain(`tr:${profile}`);
      const geom = getSharedTransportGeometry(comp, "detailed");
      expect(geom).not.toBeNull();
      expect(geom!.getAttribute("position").count).toBeGreaterThan(24);
    }
  });
});
