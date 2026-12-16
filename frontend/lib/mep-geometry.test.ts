import { describe, expect, it } from "vitest";
import { buildMepComponent } from "./mep-catalog";
import { getSharedMepGeometry, mepGeometrySignature } from "./mep-geometry";

describe("Plan 06 Shared MEPF Three.js Geometry", () => {
  it("builds and caches shared polyline ducts, pipes, cable trays & plant skids", () => {
    const ductA = buildMepComponent({
      catalogId: "mep_hvac_duct_rect",
      componentId: "d-a",
      centerlineM: [[0, 0, 3], [5, 0, 3]],
    });
    const ductB = buildMepComponent({
      catalogId: "mep_hvac_duct_rect",
      componentId: "d-b",
      centerlineM: [[0, 0, 3], [5, 0, 3]],
    });
    const gA = getSharedMepGeometry(ductA);
    const gB = getSharedMepGeometry(ductB);
    expect(gA).not.toBeNull();
    expect(gA).toBe(gB);
    expect(gA?.userData.sharedHardware).toBe(true);

    const pipe = buildMepComponent({
      catalogId: "mep_fire_pump_sprinkler",
      componentId: "p-1",
      centerlineM: [[0, 0, 3], [4, 0, 3], [4, 4, 3]],
    });
    expect(getSharedMepGeometry(pipe)).not.toBeNull();

    const tray = buildMepComponent({
      catalogId: "mep_elec_cable_tray",
      componentId: "t-1",
      centerlineM: [[0, 2, 3.2], [8, 2, 3.2]],
    });
    expect(getSharedMepGeometry(tray)).not.toBeNull();

    const ahu = buildMepComponent({
      catalogId: "mep_hvac_plant",
      componentId: "ahu-1",
    });
    expect(getSharedMepGeometry(ahu)).not.toBeNull();
  });

  it("builds shared geometries for inline MEP valves, VAV diffusers, sprinkler hydrants, busbars & SHM stations", () => {
    const cases: Array<[string, string, number, number, number, number]> = [
      ["mep.plumb.gate_check_valve", "VALVE-GATE-DN150-PN16", 285, 520, 285, 356],
      ["mep.hvac.vav_diffuser", "DIFFUSER-VAV-600X600", 600, 280, 600, 600],
      ["mep.fire.sprinkler_hydrant", "HYDRANT-PILLAR-DN100", 320, 950, 320, 320],
      ["mep.elec.busbar_riser", "BUSBAR-AL-1600A-3M", 220, 3000, 180, 220],
      ["mep.shm.sensor_station", "SHM-TILT-ACCEL-NODE", 220, 340, 160, 220],
    ];
    for (const [catalogId, variant, width_mm, height_mm, thickness_mm, length_mm] of cases) {
      const comp = {
        id: `test-${catalogId}`,
        name: catalogId,
        category: "mep",
        material_family: "steel",
        geometry: { kind: "box" as const, size: [length_mm / 1000, width_mm / 1000, height_mm / 1000] as [number, number, number] },
        transform: { position: [0, 0, 0] as [number, number, number], rotation_deg: [0, 0, 0] as [number, number, number], scale: [1, 1, 1] as [number, number, number] },
        material: { name: "Steel", family: "steel", color: "#0284C7", roughness: 0.35, metalness: 0.7 },
        universal: {
          identity: { component_id: catalogId, catalog_id: catalogId, family: "mep", variant, revision: 1 },
          geometry: { profile: "mep_inline_valve", width_mm, height_mm, thickness_mm, length_mm },
        },
      } as unknown as Parameters<typeof getSharedMepGeometry>[0];
      expect(mepGeometrySignature(comp, "detailed")).toContain("mep_inline_valve");
      const geom = getSharedMepGeometry(comp, "detailed");
      expect(geom).not.toBeNull();
      expect(geom!.getAttribute("position").count).toBeGreaterThan(24);
    }
  });
});
