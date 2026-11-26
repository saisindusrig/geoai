import { describe, expect, it } from "vitest";
import { sceneOverlayVisibility } from "./sceneVisibility";
import type { TerrainState } from "./EngineeringTerrain";

const state: TerrainState = { stage: 5, progress: 1, system: 1, topDown: false,
  terrain: true, structure: true, alignment: true, hydrology: true,
  paused: true, reduced: true, storytelling: false, structuralView: false };

describe("illustrative layer visibility", () => {
  it("hides alternative alignments with their layer", () => {
    expect(sceneOverlayVisibility({ ...state, stage: 3 }, 2, 0).alternatives).toBe(true);
    expect(sceneOverlayVisibility({ ...state, stage: 3, alignment: false }, 2, 0).alternatives).toBe(false);
  });
  it.each([1, 2, 12])("hides terrain overlays in stage %s", stage => {
    const visible = sceneOverlayVisibility({ ...state, stage }, 2, 0);
    expect(visible.boundary).toBe(true); expect(visible.nodes).toBe(true);
    const hidden = sceneOverlayVisibility({ ...state, stage, terrain: false }, 2, 0);
    expect(hidden.boundary).toBe(false); expect(hidden.nodes).toBe(false);
  });
  it("does not show bridge alignment on unrelated systems", () => {
    for (const system of [0, 2, 3]) expect(sceneOverlayVisibility({ ...state, system }, 2, 0).alignment).toBe(false);
    expect(sceneOverlayVisibility(state, 2, 0).alignment).toBe(true);
    expect(sceneOverlayVisibility({ ...state, alignment: false }, 2, 0).alignment).toBe(false);
  });
  it("retains intro and final overlay timing and reduced-motion behavior", () => {
    expect(sceneOverlayVisibility({ ...state, reduced: false }, .5, 0).nodes).toBe(false);
    expect(sceneOverlayVisibility(state, .5, 0).nodes).toBe(true);
    expect(sceneOverlayVisibility({ ...state, stage: 12 }, 8, 4).boundary).toBe(false);
    expect(sceneOverlayVisibility({ ...state, stage: 12 }, 8, 5).nodes).toBe(false);
  });
});
