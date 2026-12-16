import { describe, expect, it } from "vitest";
import { buildMepComponent } from "./mep-catalog";
import { getSharedMepGeometry } from "./mep-geometry";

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
});
