import { describe, expect, it, vi } from "vitest";
import { api } from "./api";
import { buildHardwareComponent, syncUniversalComponentEdits } from "./hardware-catalog";
import { evaluatedComponent, loadNativeGeometry, nativeGeometry, nativeKey, resolveNativeQuantities, syncHostedOpenings } from "./native-catalog";
import { componentObject, releaseComponentObject } from "./sandbox-geometry";

vi.mock("./api", () => ({ api: { post: vi.fn() } }));

const plate = () => buildHardwareComponent({
  catalogId: "hw.plate.structural", componentId: "test", variantId: "400x400x20-3x2",
});
const mesh = { units: "m", positions: [[0,0,0],[1,0,0],[0,1,0]], triangles: [[0,1,2]] };
const result = { volume_m3: .003, surface_area_m2: .35, anchors: { "hole-r1c1-top": [-.12,-.12,.01] }, mesh };

describe("native catalog cache", () => {
  it("shares repeated definitions, applies scale once and invalidates dimension changes", async () => {
    const a = plate();
    a.transform.scale = [2, 1, 1];
    const b = structuredClone(a);
    b.id = "another";
    b.transform.position = [3, 5, 7];
    vi.mocked(api.post).mockResolvedValueOnce([result]);
    await Promise.all([loadNativeGeometry([a,b]), loadNativeGeometry([b])]);
    expect(api.post).toHaveBeenCalledTimes(1);
    const geometry = nativeGeometry(a, "detailed");
    expect(geometry).toBe(nativeGeometry(b, "detailed"));
    const object = componentObject(a);
    expect(object.scale.toArray()).toEqual([1, 1, 1]);
    releaseComponentObject(object);
    a.universal!.geometry.hole_dia_mm = 31;
    expect(nativeGeometry(a, "detailed")).toBeNull();
    expect(evaluatedComponent(a, "detailed")).toBe(a);
    expect(nativeGeometry(b, "detailed")).toBe(geometry);
  });

  it("computes mass per density and count without persisting a mesh", async () => {
    const c = plate();
    c.universal!.quantities.count = 3;
    vi.mocked(api.post).mockResolvedValueOnce([result]);
    await resolveNativeQuantities([c]);
    const u = c.universal!;
    expect(u.quantities.volume_m3).toBeCloseTo(.009);
    expect(u.quantities.mass_kg).toBeCloseTo(.009 * u.material.density_kg_m3);
    expect(u.cad).not.toHaveProperty("mesh");
    expect(u.placement.snap_points.find(s => s.id === "hole-r1c1-top")?.local_m).toEqual([-.12,-.12,.01]);
  });

  it("projects door centres onto the host axis and restores wall area after removal", () => {
    const wall = plate(), door = plate();
    wall.id = "wall";
    wall.transform.rotation_deg = [0, 0, 90];
    wall.transform.position = [10, 8, 1.5];
    wall.universal!.geometry = { profile: "masonry_wall", length_mm: 5000, height_mm: 3000, dimension_source: "custom" };
    door.id = "door";
    door.universal!.geometry = { profile: "door_assembly", width_mm: 900, height_mm: 2100, dimension_source: "custom" };
    door.universal!.connections.host_component_id = wall.id;
    door.transform.position = [10, 9, 0];
    syncHostedOpenings([wall, door]);
    expect(wall.universal!.geometry.hosted_openings?.[0].offset_m).toBe(1);
    expect(wall.universal!.quantities.area_m2).toBeCloseTo(13.11);
    expect(door.transform.position[2]).toBeCloseTo(1.05);
    syncHostedOpenings([wall], [door.id]);
    expect(wall.universal!.geometry.hosted_openings).toEqual([]);
    expect(wall.universal!.quantities.area_m2).toBe(15);
  });

  it("rejects malformed meshes for the whole batch and permits a clean retry", async () => {
    const a = plate(), b = plate();
    b.universal!.geometry.pitch_x_mm = 238;
    vi.mocked(api.post).mockResolvedValueOnce([result, { ...result, mesh: { ...mesh, units: "mm" } }]);
    await expect(loadNativeGeometry([a,b])).rejects.toThrow("CAD mesh");
    expect(nativeGeometry(a, "detailed")).toBeNull();
    vi.mocked(api.post).mockResolvedValueOnce([result, result]);
    await loadNativeGeometry([a,b]);
    expect(nativeGeometry(a, "detailed")).toBeTruthy();
  });

  it("safely ignores legacy components whose universal geometry or placement is missing", async () => {
    vi.mocked(api.post).mockClear();
    const legacy = plate();
    delete (legacy.universal as unknown as Record<string, unknown>).geometry;
    expect(nativeKey(legacy, "detailed")).toBe("");
    expect(nativeGeometry(legacy, "detailed")).toBeNull();
    expect(evaluatedComponent(legacy, "detailed")).toBe(legacy);
    await loadNativeGeometry([legacy]);
    expect(api.post).not.toHaveBeenCalled();
    expect(() => syncHostedOpenings([legacy])).not.toThrow();
    expect(syncUniversalComponentEdits(legacy)).toBe(legacy);

    const noPlacement = plate();
    noPlacement.universal!.identity.catalog_id = "civil.custom.legacy";
    delete (noPlacement.universal as unknown as Record<string, unknown>).placement;
    expect(() => syncUniversalComponentEdits(noPlacement)).not.toThrow();
    expect(nativeKey(noPlacement, "detailed")).not.toBe("");

    // Known hardware catalog entry missing placement/connections/visualization/engineering
    const catalogNoPlacement = plate();
    delete (catalogNoPlacement.universal as unknown as Record<string, unknown>).placement;
    delete (catalogNoPlacement.universal as unknown as Record<string, unknown>).connections;
    delete (catalogNoPlacement.universal as unknown as Record<string, unknown>).visualization;
    delete (catalogNoPlacement.universal as unknown as Record<string, unknown>).engineering;
    catalogNoPlacement.universal!.geometry.hole_dia_mm = 25;
    expect(() => syncUniversalComponentEdits(catalogNoPlacement)).not.toThrow();

    // Cached evaluation when placement is missing must not throw on snap_points
    catalogNoPlacement.universal!.geometry.pitch_x_mm = 199;
    vi.mocked(api.post).mockResolvedValueOnce([result]);
    await loadNativeGeometry([catalogNoPlacement], "metrics");
    const evaluated = evaluatedComponent(catalogNoPlacement, "metrics");
    expect(evaluated.universal?.cad).toBeDefined();

    // Missing material/quantities returns early without throwing
    const missingQty = plate();
    delete (missingQty.universal as unknown as Record<string, unknown>).quantities;
    expect(syncUniversalComponentEdits(missingQty)).toBe(missingQty);
  });
});
