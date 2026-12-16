import { describe, expect, it } from "vitest";
import {
  buildGeotechComponent,
  computeCutAndFillLocal,
  GEOTECH_CATALOG_ITEMS,
  GEOTECH_FAMILIES,
  sampleTerrainElevationLocal,
  type TerrainSurfaceData,
} from "./geotech-catalog";
import { computeHardwareVolumeAndMass } from "./universal-component";
import { estimateDocument } from "./editable-model";
import { resolveComponentDisplayAlpha } from "./sandbox-cesium";
import type { EditableModelDocument } from "./types";

describe("geotech-catalog, cut/fill, and ground opacity", () => {
  it("exposes all 4 geotech families and 10 SKUs with exact frustum volumes", () => {
    expect(GEOTECH_FAMILIES).toHaveLength(4);
    expect(GEOTECH_CATALOG_ITEMS).toHaveLength(10);

    const sloped = buildGeotechComponent({
      catalogId: "geo.shallow.pad_footing",
      componentId: "pad-1",
      variantId: "PAD-SLOPED-2.4x2.4",
    });
    // Frustum volume = (0.6/3) * (2.4*2.4 + 0.65*0.65 + sqrt(2.4*2.4*0.65*0.65))
    const vol = computeHardwareVolumeAndMass(sloped.universal!.geometry, 2450, 1).volume_m3;
    expect(vol).toBeCloseTo(1.5485, 3);
  });

  it("samples terrain bilinearly, computes cut/fill, and lowers ground opacity selectively", () => {
    const existing: TerrainSurfaceData = {
      surface_id: "ex",
      crs: "EPSG:32643",
      vertical_datum: "MSL",
      min_x_m: 0,
      max_x_m: 10,
      min_y_m: 0,
      max_y_m: 10,
      elevation_grid: [
        [10, 10, 10],
        [10, 10, 10],
        [10, 10, 10],
      ],
    };
    const proposed: TerrainSurfaceData = {
      ...existing,
      surface_id: "prop",
      elevation_grid: [
        [8, 8, 8],
        [8, 8, 8],
        [8, 8, 8],
      ],
    };
    expect(sampleTerrainElevationLocal(existing, 5, 5)).toBe(10);
    const cf = computeCutAndFillLocal(existing, proposed);
    expect(cf.cut_volume_m3).toBeCloseTo(200, 1);

    const terrainComp = buildGeotechComponent({
      catalogId: "geo.terrain.surface",
      componentId: "terrain-1",
      variantId: "EXISTING-20x20",
      elevationGrid: existing.elevation_grid,
      cutVolumeM3: cf.cut_volume_m3,
    });
    const footingComp = buildGeotechComponent({
      catalogId: "geo.shallow.pad_footing",
      componentId: "footing-1",
      variantId: "PAD-FLAT-2x2",
    });
    // Ground opacity 0.3 makes terrain translucent (0.3) while footing stays opaque (1.0)
    expect(resolveComponentDisplayAlpha(terrainComp, false, "off", {}, 0.3)).toBeCloseTo(0.3, 2);
    expect(resolveComponentDisplayAlpha(footingComp, false, "off", {}, 0.3)).toBe(1.0);

    const doc: EditableModelDocument = {
      schema_version: 1,
      project_id: 1,
      scenario_id: 1,
      project_type: "building",
      units: "metric",
      origin: { lng: 0, lat: 0, elevation_m: 0, heading_deg: 0 },
      generator_parameters: {},
      metadata: { source: "test", frame: "local_enu_meters" },
      components: [
        buildGeotechComponent({
          catalogId: "geo.earthwork.excavation_fill",
          componentId: "ex-1",
          variantId: "EXCAV-PIT-3x3",
          cutVolumeM3: 18,
          fillVolumeM3: 6,
        }),
      ],
    };
    const impact = estimateDocument(doc);
    expect(impact?.quantities.excavation_m3).toBeCloseTo(18, 2);
    expect(impact?.quantities.backfill_m3).toBeCloseTo(6, 2);
  });
});
