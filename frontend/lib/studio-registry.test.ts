import { describe, expect, it } from "vitest";
import {
  STUDIO_IDS,
  STUDIO_LIST,
  STUDIO_REGISTRY,
  defaultStudioForProjectType,
  isValidStudioId,
} from "./studio-registry";

describe("studio-registry", () => {
  it("exposes all 4 engineering studios in canonical order", () => {
    expect(STUDIO_IDS).toEqual(["architecture", "structural", "mepf", "civil"]);
    expect(STUDIO_LIST).toHaveLength(4);
    expect(STUDIO_LIST.map((s) => s.id)).toEqual([...STUDIO_IDS]);
  });

  it("validates studio IDs strictly via isValidStudioId", () => {
    for (const id of STUDIO_IDS) {
      expect(isValidStudioId(id)).toBe(true);
    }
    expect(isValidStudioId("steel")).toBe(false);
    expect(isValidStudioId("")).toBe(false);
    expect(isValidStudioId(null)).toBe(false);
    expect(isValidStudioId(42)).toBe(false);
  });

  it("maps project types to the expected default studio", () => {
    expect(defaultStudioForProjectType(undefined)).toBe("architecture");
    expect(defaultStudioForProjectType(null)).toBe("architecture");
    expect(defaultStudioForProjectType("building")).toBe("architecture");
    expect(defaultStudioForProjectType("commercial_tower")).toBe("architecture");

    expect(defaultStudioForProjectType("steel_shed")).toBe("structural");
    expect(defaultStudioForProjectType("warehouse")).toBe("structural");
    expect(defaultStudioForProjectType("truss")).toBe("structural");

    expect(defaultStudioForProjectType("substation")).toBe("mepf");
    expect(defaultStudioForProjectType("pipeline")).toBe("mepf");
    expect(defaultStudioForProjectType("hvac")).toBe("mepf");

    expect(defaultStudioForProjectType("road")).toBe("civil");
    expect(defaultStudioForProjectType("BRIDGE")).toBe("civil");
    expect(defaultStudioForProjectType("railway")).toBe("civil");
    expect(defaultStudioForProjectType("dam")).toBe("civil");
  });

  it("maintains non-empty 2D views, overlays, schedules, slash commands, and DAG triggers per studio", () => {
    const allSlashCommands = new Set<string>();

    for (const id of STUDIO_IDS) {
      const def = STUDIO_REGISTRY[id];
      expect(def.id).toBe(id);
      expect(def.label.length).toBeGreaterThan(0);
      expect(def.accentColor).toMatch(/^#[0-9a-f]{6}$/i);
      expect(def.availableJurisdictions).toEqual(["IN", "US", "EU", "UK"]);
      expect(def.triggerDagNode.length).toBeGreaterThan(0);

      expect(def.supported2DViews.some((v) => v.kind === def.default2DViewKind)).toBe(true);
      expect(def.supported2DViews.some((v) => v.kind === "dag_graph")).toBe(true);

      expect(def.overlayModes.length).toBeGreaterThanOrEqual(4);
      expect(def.scheduleTabs.length).toBeGreaterThanOrEqual(3);
      expect(def.inspectorTabs.length).toBeGreaterThanOrEqual(3);
      expect(def.toolRailActions.length).toBeGreaterThanOrEqual(3);
      expect(Object.keys(def.defaultParameters).length).toBeGreaterThanOrEqual(5);

      expect(def.slashCommands).toContain("/propagate");
      for (const cmd of def.slashCommands) {
        expect(cmd.startsWith("/")).toBe(true);
        allSlashCommands.add(cmd);
      }
    }

    expect(allSlashCommands).toEqual(
      new Set(["/arch", "/shell", "/modal", "/hap", "/etap", "/cfd", "/corridor", "/plaxis", "/propagate"]),
    );
    expect(STUDIO_REGISTRY.civil.defaultViewportEngine).toBe("cesium");
    expect(STUDIO_REGISTRY.civil.starterProjectType).toBe("road");
    expect(STUDIO_REGISTRY.architecture.defaultViewportEngine).toBe("cad3d");
    expect(STUDIO_REGISTRY.architecture.starterProjectType).toBe("building");
  });
});
