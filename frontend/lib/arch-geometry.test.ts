import { describe, expect, it } from "vitest";
import { buildArchComponent } from "./arch-catalog";
import { getSharedArchGeometry } from "./arch-geometry";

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
});
