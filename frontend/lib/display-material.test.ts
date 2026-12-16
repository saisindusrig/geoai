import { describe, expect, it } from "vitest";
import { displayMaterial } from "@/lib/display-material";
import type { EditableModelComponent } from "@/lib/types";

const makeComponent = (overrides: Partial<EditableModelComponent> = {}): EditableModelComponent =>
  ({
    id: "comp-1",
    name: "Test Member",
    category: "structural",
    geometry: { type: "box", size: [1, 1, 1] },
    transform: { position: [0, 0, 0], rotation: [0, 0, 0], scale: [1, 1, 1] },
    ...overrides,
  }) as EditableModelComponent;

describe("displayMaterial (null-safe P0 Cesium crash guard)", () => {
  it("distinguishes display finishes without mutating engineering or saved inputs", () => {
    const base = {
      id: "a",
      name: "Concept",
      category: "building",
      material: { name: "Conceptual", color: "#808080", roughness: 0.75, metalness: 0 },
      metadata: { componentRole: "column", E_Pa: 200e9 },
    } as unknown as EditableModelComponent;
    const original = JSON.stringify(base);
    const column = displayMaterial(base);
    const slab = displayMaterial({ ...base, metadata: { ...base.metadata, componentRole: "slab" } });
    const footing = displayMaterial({ ...base, metadata: { ...base.metadata, componentRole: "footing" } });
    expect(column.finish).toContain("appearance");
    expect(column.color).not.toBe(slab.color);
    expect(slab.color).not.toBe(footing.color);
    expect(JSON.stringify(base)).toBe(original);
    expect(column).not.toHaveProperty("E_Pa");
  });

  it("never throws when component.material is completely undefined (Project #51 crash case)", () => {
    const comp = makeComponent({
      name: "Steel Arch Rib",
      category: "arch_rib",
      material: undefined,
    });
    const res = displayMaterial(comp);
    expect(res.color).toBeTruthy();
    expect(typeof res.color).toBe("string");
    expect(res.finish).toContain("Steel");
  });

  it("never throws when component.material exists but material.color is undefined", () => {
    const comp = makeComponent({
      name: "Battered Pier",
      category: "column",
      material: { name: "M35 Concrete" } as EditableModelComponent["material"],
    });
    const res = displayMaterial(comp);
    expect(res.color).toBeTruthy();
    expect(res.finish).toContain("Concrete");
  });

  it("falls back to universal.visualization.appearance.color when top-level material is missing", () => {
    const comp = makeComponent({
      name: "Custom Element",
      category: "custom",
      material: undefined,
      universal: {
        visualization: {
          appearance: { color: "#4a90e2", opacity: 0.85 },
        },
      },
    } as unknown as Partial<EditableModelComponent>);
    const res = displayMaterial(comp);
    expect(res.color).toBe("#4a90e2");
    expect(res.opacity).toBe(0.85);
  });

  it("returns translucent glazing finish with opacity < 1 for curtain walls and skylights", () => {
    const comp = makeComponent({
      name: "Eye Atrium Curtain Glazing",
      category: "glazing_curtain",
      material: { name: "Glazing", color: "#8cc8e8", opacity: 0.42 } as unknown as EditableModelComponent["material"],
    });
    const res = displayMaterial(comp);
    expect(res.finish).toBe("Architectural structural glazing");
    expect(res.opacity).toBeCloseTo(0.42, 2);
  });

  it("handles invalid color strings gracefully without throwing in Three.Color", () => {
    const comp = makeComponent({
      name: "Standing Seam Zinc Shell",
      category: "cladding",
      material: { name: "Zinc", color: "not-a-color" } as EditableModelComponent["material"],
    });
    const res = displayMaterial(comp);
    expect(res.color).toBeTruthy();
    expect(res.finish).toBe("Standing-seam architectural zinc");
  });

  it("renders rebar cages with ribbed reinforcing steel finish", () => {
    const comp = makeComponent({
      name: "Pier Rebar Cage",
      category: "rebar_cage",
      material: undefined,
    });
    const res = displayMaterial(comp);
    expect(res.color).toBe("#a85432");
    expect(res.finish).toBe("Ribbed reinforcing steel");
  });
});
