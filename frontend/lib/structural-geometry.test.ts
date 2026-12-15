import { describe, expect, it } from "vitest";
import { buildStructuralComponent } from "./structural-catalog";
import { getSharedStructuralGeometry } from "./structural-geometry";

describe("Plan 04 Shared Structural Three.js Geometry", () => {
  it("builds and caches shared I-section, tapered PEB, RHS hollow, and MERO node geometries", () => {
    const beamA = buildStructuralComponent({ catalogId: "str_steel_i_section", componentId: "i-a" });
    const beamB = buildStructuralComponent({ catalogId: "str_steel_i_section", componentId: "i-b" });
    const geomA = getSharedStructuralGeometry(beamA);
    const geomB = getSharedStructuralGeometry(beamB);
    expect(geomA).not.toBeNull();
    expect(geomA).toBe(geomB);
    expect(geomA?.userData.sharedHardware).toBe(true);

    const tapered = buildStructuralComponent({ catalogId: "str_steel_peb_tapered", componentId: "t1" });
    const taperedGeom = getSharedStructuralGeometry(tapered);
    expect(taperedGeom).not.toBeNull();
    expect(taperedGeom?.getAttribute("position").count).toBeGreaterThanOrEqual(36);

    const rhs = buildStructuralComponent({ catalogId: "str_steel_hollow_section", componentId: "r1" });
    expect(getSharedStructuralGeometry(rhs)).not.toBeNull();

    const mero = buildStructuralComponent({
      catalogId: "str_steel_purlin_spaceframe",
      componentId: "m1",
      variantId: "MERO-BALL-180",
    });
    // Force mero_node profile check
    mero.universal!.geometry.profile = "mero_node";
    expect(getSharedStructuralGeometry(mero)).not.toBeNull();
  });

  it("builds watertight thickened triangulated hypar shell geometry from shell_grid", () => {
    const grid: [number, number, number][][] = [
      [[0, 0, 4], [5, 0, 5]],
      [[0, 5, 5], [5, 5, 4]],
    ];
    const shell = buildStructuralComponent({
      catalogId: "str_longspan_dome_shell",
      componentId: "sh1",
      shellGrid: grid,
      positionM: [2.5, 2.5, 4.5],
    });
    const sg = getSharedStructuralGeometry(shell);
    expect(sg).not.toBeNull();
    // 2 top tris + 2 bottom tris + 4 perimeter edge skirt quads (8 tris) = 12 tris = 36 vertices
    expect(sg?.getAttribute("position").count).toBe(36);
  });
});
