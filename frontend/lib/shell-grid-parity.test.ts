import { describe, expect, it } from "vitest";
import {
  buildShellGridGeometry,
  getSharedStructuralGeometry,
  hashShellGrid,
  structuralGeometrySignature,
} from "./structural-geometry";
import { archGeometrySignature, getSharedArchGeometry } from "./arch-geometry";
import { resolveComponentDisplayAlpha } from "./sandbox-cesium";
import type { EditableModelComponent } from "./types";

function makeCurvedShellGrid(signY = 1): [number, number, number][][] {
  // 3x3 curved parabolic shell patch
  const grid: [number, number, number][][] = [];
  for (let r = 0; r < 3; r++) {
    const row: [number, number, number][] = [];
    const x = r * 2.0;
    for (let c = 0; c < 3; c++) {
      const y = signY * c * 2.0;
      const z = 4.0 + 0.6 * Math.sin((r / 2) * Math.PI) * Math.sin((c / 2) * Math.PI);
      row.push([x, y, z]);
    }
    grid.push(row);
  }
  return grid;
}

function makeUniversalComponent(
  overrides: Partial<EditableModelComponent> & {
    catalogId: string;
    profile: string;
    shellGrid?: [number, number, number][][];
    thicknessMm?: number;
  },
): EditableModelComponent {
  return {
    id: overrides.id ?? "test_comp",
    name: overrides.name ?? "Test Shell Component",
    category: overrides.category ?? "shells",
    layer_group: overrides.layer_group ?? "shells",
    structural_tier: overrides.structural_tier ?? "outer_envelope_finishes",
    material_family: overrides.material_family ?? "concrete",
    parent_id: null,
    locked: false,
    material: { name: "Test Material", color: "#9aa6b2", roughness: 0.7, metalness: 0.05 },
    visible: true,
    geometry: { kind: "box", size: [4, 4, 0.2] },
    transform: overrides.transform ?? {
      position: [2, 2, 4.2],
      rotation_deg: [0, 0, 0],
      scale: [1, 1, 1],
    },
    metadata: overrides.metadata ?? {},
    universal: {
      identity: {
        component_id: overrides.id ?? "test_comp",
        catalog_id: overrides.catalogId,
        family: "structural_longspan",
        variant: "DEFAULT",
        revision: 1,
      },
      geometry: {
        profile: overrides.profile,
        width_mm: 4000,
        height_mm: 4000,
        length_mm: 4000,
        thickness_mm: overrides.thicknessMm ?? 120,
        shell_grid: overrides.shellGrid,
      },
      material: {
        family: overrides.material_family ?? "concrete",
        grade: "M35",
      },
    } as unknown as EditableModelComponent["universal"],
  };
}

describe("Watertight thickened shell_grid & CesiumJS X-Ray parity", () => {
  it("builds a closed thickened solid (top + bottom + 4 perimeter rims) with finite normals", () => {
    const grid = makeCurvedShellGrid(1);
    const geom = buildShellGridGeometry(grid, [2, 2, 4.2], 0.14);
    const pos = geom.getAttribute("position");
    const norm = geom.getAttribute("normal");
    expect(pos).toBeDefined();
    expect(norm).toBeDefined();

    const triCount = pos.count / 3;
    // For a 3x3 grid (2x2 quads = 8 top tris + 8 bottom tris + 4*2*2 = 16 rim tris = 32 tris)
    expect(triCount).toBe(32);

    // Every vertex position & normal must be finite and have non-zero vertical extent (>= thickness)
    geom.computeBoundingBox();
    const bb = geom.boundingBox!;
    expect(bb.max.z - bb.min.z).toBeGreaterThanOrEqual(0.13);
    for (let i = 0; i < pos.count; i++) {
      expect(Number.isFinite(pos.getX(i))).toBe(true);
      expect(Number.isFinite(pos.getY(i))).toBe(true);
      expect(Number.isFinite(pos.getZ(i))).toBe(true);
      expect(Number.isFinite(norm.getX(i))).toBe(true);
      expect(Number.isFinite(norm.getY(i))).toBe(true);
      expect(Number.isFinite(norm.getZ(i))).toBe(true);
    }
    geom.dispose();
  });

  it("distinguishes mirrored shell_grids of identical dimensions in structural & arch cache signatures", () => {
    const gridLeft = makeCurvedShellGrid(1);
    const gridRight = makeCurvedShellGrid(-1);
    expect(hashShellGrid(gridLeft, [2, 2, 4.2], 120)).not.toBe(
      hashShellGrid(gridRight, [2, -2, 4.2], 120),
    );

    const shellL = makeUniversalComponent({
      id: "shell_l",
      catalogId: "str_longspan_dome_shell",
      profile: "dome_shell",
      shellGrid: gridLeft,
      thicknessMm: 100,
    });
    const shellR = makeUniversalComponent({
      id: "shell_r",
      catalogId: "str_longspan_dome_shell",
      profile: "dome_shell",
      shellGrid: gridRight,
      thicknessMm: 100,
      transform: { position: [2, -2, 4.2], rotation_deg: [0, 0, 0], scale: [1, 1, 1] },
    });
    expect(structuralGeometrySignature(shellL, "detailed")).not.toBe(
      structuralGeometrySignature(shellR, "detailed"),
    );
    const strGeom = getSharedStructuralGeometry(shellL, "detailed");
    expect(strGeom).not.toBeNull();
    expect(strGeom!.getAttribute("position").count / 3).toBe(32);

    const glassL = makeUniversalComponent({
      id: "eye_l",
      category: "glazing",
      material_family: "glazing",
      catalogId: "arch_curtain_wall",
      profile: "curtain_wall",
      shellGrid: gridLeft,
      thicknessMm: 45,
    });
    const glassR = makeUniversalComponent({
      id: "eye_r",
      category: "glazing",
      material_family: "glazing",
      catalogId: "arch_curtain_wall",
      profile: "curtain_wall",
      shellGrid: gridRight,
      thicknessMm: 45,
      transform: { position: [2, -2, 4.2], rotation_deg: [0, 0, 0], scale: [1, 1, 1] },
    });
    expect(archGeometrySignature(glassL, "detailed")).not.toBe(
      archGeometrySignature(glassR, "detailed"),
    );
    const archGeomSimple = getSharedArchGeometry(glassL, "simplified");
    expect(archGeomSimple).not.toBeNull();
    expect(archGeomSimple!.getAttribute("position").count / 3).toBe(32);

    const archGeom = getSharedArchGeometry(glassL, "detailed");
    expect(archGeom).not.toBeNull();
    expect(archGeom!.getAttribute("position").count / 3).toBeGreaterThan(32);
  });

  it("handles CesiumJS X-Ray modes cleanly for outer shells, glazing, concrete, and steel ribs", () => {
    const shellComp = makeUniversalComponent({
      id: "body_shell",
      category: "shells",
      material_family: "concrete",
      catalogId: "str_longspan_dome_shell",
      profile: "dome_shell",
    });
    const glassComp = makeUniversalComponent({
      id: "eye_glass",
      category: "glazing",
      material_family: "glazing",
      catalogId: "arch_curtain_wall",
      profile: "curtain_wall",
    });
    const steelRib = makeUniversalComponent({
      id: "spine_rib",
      category: "steel",
      structural_tier: "primary_structure",
      material_family: "steel",
      catalogId: "str_steel_hollow_section",
      profile: "rhs_tube",
    });

    // Normal mode -> all opaque
    expect(resolveComponentDisplayAlpha(shellComp, false, "off")).toBe(1.0);
    expect(resolveComponentDisplayAlpha(glassComp, false, "off")).toBe(1.0);
    expect(resolveComponentDisplayAlpha(steelRib, false, "off")).toBe(1.0);

    // Envelope X-Ray -> outer shells & glazing translucent (0.15), primary steel opaque (1.0)
    expect(resolveComponentDisplayAlpha(shellComp, false, "envelope")).toBe(0.15);
    expect(resolveComponentDisplayAlpha(glassComp, false, "envelope")).toBe(0.15);
    expect(resolveComponentDisplayAlpha(steelRib, false, "envelope")).toBe(1.0);

    // Concrete X-Ray -> concrete shell translucent (0.22), glazing translucent (0.16), steel opaque (1.0)
    expect(resolveComponentDisplayAlpha(shellComp, false, "concrete")).toBe(0.22);
    expect(resolveComponentDisplayAlpha(glassComp, false, "concrete")).toBe(0.16);
    expect(resolveComponentDisplayAlpha(steelRib, false, "concrete")).toBe(1.0);
  });
});
