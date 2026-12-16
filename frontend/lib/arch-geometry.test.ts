import { describe, expect, it } from "vitest";
import { buildArchComponent } from "./arch-catalog";
import { archGeometrySignature, getSharedArchGeometry } from "./arch-geometry";

describe("Plan 05 Shared Architectural Three.js Geometry", () => {
  it("builds and caches shared curtain wall, door, window, railing & elevator geometries", () => {
    const cwA = buildArchComponent({ catalogId: "arch_curtain_wall", componentId: "cw-a" });
    const cwB = buildArchComponent({ catalogId: "arch_curtain_wall", componentId: "cw-b" });
    const geomA = getSharedArchGeometry(cwA);
    const geomB = getSharedArchGeometry(cwB);
    expect(geomA).not.toBeNull();
    expect(geomA).toBe(geomB);
    expect(geomA?.userData.sharedHardware).toBe(true);

    const door = buildArchComponent({ catalogId: "arch_door_assembly", componentId: "d1" });
    expect(getSharedArchGeometry(door)).not.toBeNull();

    const win = buildArchComponent({ catalogId: "arch_window_assembly", componentId: "win1" });
    expect(getSharedArchGeometry(win)).not.toBeNull();

    const rail = buildArchComponent({ catalogId: "arch_railing_ada_ramp", componentId: "r1" });
    expect(getSharedArchGeometry(rail)).not.toBeNull();

    const elev = buildArchComponent({ catalogId: "arch_elevator_escalator", componentId: "e1" });
    expect(getSharedArchGeometry(elev)).not.toBeNull();
  });

  it("builds shared geometries for escalator truss and Collection 11 security/site fixtures", () => {
    const cases: Array<[string, string, string, number, number, number, number]> = [
      ["arch.conv.escalator_truss", "ESC-30DEG-1000MM-4.5M", "escalator_truss", 1650, 4500, 9800, 9800],
      ["arch.site.hydraulic_bollard", "BOLLARD-HYD-K12-275", "site_security_fixture", 275, 900, 275, 275],
      ["arch.site.boom_barrier", "BARRIER-BOOM-6M", "site_security_fixture", 6000, 1100, 420, 6000],
      ["arch.site.catch_basin_manhole", "MANHOLE-RCC-1200", "site_security_fixture", 1500, 2200, 1500, 1500],
    ];
    for (const [catalogId, variant, profile, width_mm, height_mm, thickness_mm, length_mm] of cases) {
      const comp = {
        id: `test-${catalogId}`,
        name: catalogId,
        category: "siteworks",
        material_family: "steel",
        geometry: { kind: "box" as const, size: [length_mm / 1000, width_mm / 1000, height_mm / 1000] as [number, number, number] },
        transform: { position: [0, 0, 0] as [number, number, number], rotation_deg: [0, 0, 0] as [number, number, number], scale: [1, 1, 1] as [number, number, number] },
        material: { name: "Steel", family: "steel", color: "#94A3B8", roughness: 0.35, metalness: 0.8 },
        universal: {
          identity: { component_id: catalogId, catalog_id: catalogId, family: "arch", variant, revision: 1 },
          geometry: { profile, width_mm, height_mm, thickness_mm, length_mm },
        },
      } as unknown as Parameters<typeof getSharedArchGeometry>[0];
      expect(archGeometrySignature(comp, "detailed")).toContain(profile);
      const geom = getSharedArchGeometry(comp, "detailed");
      expect(geom).not.toBeNull();
      expect(geom!.getAttribute("position").count).toBeGreaterThan(24);
    }
  });
});
