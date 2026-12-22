import type { EditableModelComponent } from "@/lib/types";
import {
  computeHardwareVolumeAndMass,
  resolveEffectiveProfile,
  type UniversalComponentData,
  type UniversalMaterialFamily,
} from "@/lib/universal-component";
import geotechData from "./geotech-catalog.generated.json";

export interface GeotechFamilyMeta {
  id: string;
  label: string;
  discipline: string;
}

export interface GeotechVariant {
  variant_id: string;
  label: string;
  width_mm?: number | null;
  height_mm?: number | null;
  thickness_mm?: number | null;
  diameter_mm?: number | null;
  length_mm?: number | null;
  outer_diameter_mm?: number | null;
  inner_diameter_mm?: number | null;
  top_width_mm?: number | null;
  top_height_mm?: number | null;
  stem_thickness_mm?: number | null;
  embedment_m?: number | null;
  stratum_soil_type?: string | null;
  grade?: string;
  yield_strength_mpa?: number | null;
}

export interface GeotechCatalogItem {
  catalog_id: string;
  name: string;
  family: string;
  profile: string;
  standards: string[];
  variants: GeotechVariant[];
  material: {
    material_id: string;
    family: UniversalMaterialFamily;
    standard: string;
    density_kg_m3: number;
    finish: string;
  };
  appearance: {
    color: string;
    roughness: number;
    metalness: number;
    finish: string;
  };
  ifc_entity: string;
  ifc_predefined_type: string;
  uniformat_code: string;
  uniclass_code: string;
  compatible_interfaces: string[];
  layer: string;
  structural_tier: "subsurface_foundation";
  installation_stage: string;
  included_in_qty: boolean;
}

export interface TerrainSurfaceData {
  surface_id: string;
  crs: string;
  vertical_datum: string;
  min_x_m: number;
  max_x_m: number;
  min_y_m: number;
  max_y_m: number;
  elevation_grid: number[][];
}

export const GEOTECH_FAMILIES = geotechData.families as GeotechFamilyMeta[];
export const GEOTECH_CATALOG_ITEMS = geotechData.items as GeotechCatalogItem[];

export function getGeotechCatalogItem(catalogId: string): GeotechCatalogItem | undefined {
  return GEOTECH_CATALOG_ITEMS.find((item) => item.catalog_id === catalogId);
}

export function searchGeotechCatalog(opts: { family?: string; query?: string } = {}): GeotechCatalogItem[] {
  const tokens = (opts.query ?? "").trim().toLowerCase().split(/\s+/).filter(Boolean);
  return GEOTECH_CATALOG_ITEMS.filter((item) => {
    if (opts.family && item.family !== opts.family) return false;
    if (tokens.length === 0) return true;
    const haystack = [
      item.catalog_id,
      item.name,
      item.family,
      ...item.standards,
      ...item.variants.map((v) => `${v.variant_id} ${v.label}`),
    ]
      .join(" ")
      .toLowerCase();
    return tokens.every((tok) => haystack.includes(tok));
  });
}

export function sampleTerrainElevationLocal(
  surface: TerrainSurfaceData,
  xM: number,
  yM: number,
  fallbackZ = 0,
): number {
  const grid = surface.elevation_grid;
  const rows = grid.length;
  const cols = rows > 0 ? grid[0].length : 0;
  if (rows === 0 || cols === 0) return fallbackZ;
  if (rows === 1 || cols === 1) return grid[0][0];

  const u = Math.max(0, Math.min(1, (xM - surface.min_x_m) / Math.max(1e-6, surface.max_x_m - surface.min_x_m)));
  const v = Math.max(0, Math.min(1, (yM - surface.min_y_m) / Math.max(1e-6, surface.max_y_m - surface.min_y_m)));
  const fc = u * (cols - 1);
  const fr = v * (rows - 1);
  const c0 = Math.floor(fc);
  const r0 = Math.floor(fr);
  const c1 = Math.min(cols - 1, c0 + 1);
  const r1 = Math.min(rows - 1, r0 + 1);
  const tc = fc - c0;
  const tr = fr - r0;
  const z00 = grid[r0][c0];
  const z10 = grid[r0][c1];
  const z01 = grid[r1][c0];
  const z11 = grid[r1][c1];
  return Number(((1 - tc) * (1 - tr) * z00 + tc * (1 - tr) * z10 + (1 - tc) * tr * z01 + tc * tr * z11).toFixed(4));
}

export function computeCutAndFillLocal(existing: TerrainSurfaceData, proposed: TerrainSurfaceData) {
  const rows = Math.max(2, existing.elevation_grid.length);
  const cols = Math.max(2, existing.elevation_grid[0].length);
  const spanX = Math.max(0.1, existing.max_x_m - existing.min_x_m);
  const spanY = Math.max(0.1, existing.max_y_m - existing.min_y_m);
  const dx = spanX / (cols - 1);
  const dy = spanY / (rows - 1);
  const cellArea = dx * dy;
  let cutM3 = 0;
  let fillM3 = 0;

  for (let r = 0; r < rows - 1; r++) {
    for (let c = 0; c < cols - 1; c++) {
      const corners: [number, number][] = [
        [existing.min_x_m + c * dx, existing.min_y_m + r * dy],
        [existing.min_x_m + (c + 1) * dx, existing.min_y_m + r * dy],
        [existing.min_x_m + c * dx, existing.min_y_m + (r + 1) * dy],
        [existing.min_x_m + (c + 1) * dx, existing.min_y_m + (r + 1) * dy],
      ];
      const avg =
        corners.reduce(
          (acc, [cx, cy]) => acc + (sampleTerrainElevationLocal(existing, cx, cy) - sampleTerrainElevationLocal(proposed, cx, cy)),
          0,
        ) / 4;
      if (avg >= 0) cutM3 += avg * cellArea;
      else fillM3 += -avg * cellArea;
    }
  }
  return {
    cut_volume_m3: Number(cutM3.toFixed(3)),
    fill_volume_m3: Number(fillM3.toFixed(3)),
    net_earthwork_m3: Number((cutM3 - fillM3).toFixed(3)),
  };
}

export interface BuildGeotechComponentOptions {
  catalogId: string;
  componentId: string;
  variantId?: string | null;
  positionM?: [number, number, number];
  rotationDeg?: [number, number, number];
  crs?: string;
  verticalDatum?: string;
  elevationGrid?: number[][] | null;
  cutVolumeM3?: number | null;
  fillVolumeM3?: number | null;
  missingEvidence?: string[];
}

export function buildGeotechComponent(opts: BuildGeotechComponentOptions): EditableModelComponent {
  const entry = getGeotechCatalogItem(opts.catalogId);
  if (!entry) throw new Error(`Unknown geotech catalog_id: ${opts.catalogId}`);
  const variant =
    (opts.variantId ? entry.variants.find((v) => v.variant_id === opts.variantId) : undefined) ?? entry.variants[0];

  const effProfile = resolveEffectiveProfile(entry.profile, opts.catalogId, variant.variant_id);
  const geom: UniversalComponentData["geometry"] = {
    profile: effProfile,
    width_mm: variant.width_mm ?? null,
    height_mm: variant.height_mm ?? null,
    thickness_mm: variant.thickness_mm ?? null,
    diameter_mm: variant.diameter_mm ?? null,
    length_mm: variant.length_mm ?? null,
    outer_diameter_mm: variant.outer_diameter_mm ?? null,
    inner_diameter_mm: variant.inner_diameter_mm ?? null,
    top_width_mm: variant.top_width_mm ?? null,
    top_height_mm: variant.top_height_mm ?? null,
    stem_thickness_mm: variant.stem_thickness_mm ?? null,
    embedment_m: variant.embedment_m ?? null,
    stratum_soil_type: variant.stratum_soil_type ?? null,
    crs: opts.crs ?? null,
    vertical_datum: opts.verticalDatum ?? null,
    elevation_grid: opts.elevationGrid ?? null,
    cut_volume_m3: opts.cutVolumeM3 ?? null,
    fill_volume_m3: opts.fillVolumeM3 ?? null,
    dimension_source: "standard_catalog",
    modified_from_variant: null,
    custom_note: null,
  };

  const { length_m, area_m2, volume_m3, mass_kg } = computeHardwareVolumeAndMass(
    geom,
    entry.material.density_kg_m3,
    1,
  );
  const wM = Math.max(0.1, (geom.width_mm ?? geom.outer_diameter_mm ?? geom.diameter_mm ?? 2000) / 1000);
  const hM = Math.max(0.1, (geom.height_mm ?? geom.outer_diameter_mm ?? geom.diameter_mm ?? 2000) / 1000);
  const tM = Math.max(0.05, (geom.thickness_mm ?? geom.length_mm ?? 500) / 1000);
  const bbox: [number, number, number] = [wM, hM, tM];
  const pos = opts.positionM ?? [0, 0, 0];
  const rot = opts.rotationDeg ?? [0, 0, 0];
  const missing = opts.missingEvidence ?? [];

  const universal: UniversalComponentData = {
    identity: {
      component_id: opts.componentId,
      catalog_id: opts.catalogId,
      family: entry.family,
      variant: variant.variant_id,
      revision: 1,
    },
    geometry: geom,
    material: {
      material_id: entry.material.material_id,
      family: entry.material.family,
      grade: variant.grade ?? "M30 Concrete",
      standard: entry.material.standard,
      density_kg_m3: entry.material.density_kg_m3,
      finish: entry.material.finish,
    },
    placement: {
      position_m: pos,
      rotation_deg: rot,
      scale: [1, 1, 1],
      local_axes: { x: [1, 0, 0], y: [0, 1, 0], z: [0, 0, 1] },
      snap_points: [
        { id: "origin", label: "Foundation Origin", role: "host_face", local_m: [0, 0, 0], normal_local: [0, 0, 1], interface_type: entry.profile },
      ],
    },
    connections: {
      attachment_points: ["origin"],
      host_component_id: null,
      compatible_interfaces: [...entry.compatible_interfaces],
      constraints: [],
    },
    engineering: {
      yield_strength_mpa: variant.yield_strength_mpa ?? null,
      standards: [...entry.standards],
      source_type: "standard_catalog",
      evidence: missing.length ? `Preliminary (missing: ${missing.join(", ")})` : `Geotech catalog spec (${entry.standards.join(", ")})`,
      engineering_status: missing.length ? "preliminary_unvalidated" : "catalog_standard_unverified_project",
      missing_evidence: missing,
    },
    quantities: {
      count: 1,
      length_m,
      area_m2,
      volume_m3,
      mass_kg,
      unit: "m3",
      included: entry.included_in_qty,
    },
    bim: {
      ifc_entity: entry.ifc_entity,
      ifc_predefined_type: entry.ifc_predefined_type,
      properties: {
        Standard: entry.standards.join(", "),
        Variant: variant.variant_id,
        CRS: opts.crs ?? "LOCAL",
        VerticalDatum: opts.verticalDatum ?? "LOCAL",
      },
      requested_lod: 350,
      achieved_lod: 350,
      uniformat_code: entry.uniformat_code,
      uniclass_code: entry.uniclass_code,
    },
    visualization: {
      appearance: { ...entry.appearance },
      simplified_proxy: { kind: "box", size_m: bbox },
      xray_layer: { structural_tier: "subsurface_foundation", layer_group: "Subsurface & Foundation" },
      detail_zoom_threshold_m: 30,
    },
    construction: {
      installation_stage: entry.installation_stage,
      assembly_id: null,
      assembly_role: entry.profile,
      parent_id: null,
    },
  };

  const isCyl = ["pile", "helical_pile", "micropile"].includes(entry.profile);
  const geometry: EditableModelComponent["geometry"] = isCyl
    ? { kind: "cylinder", start: [0, 0, -tM * 0.5], end: [0, 0, tM * 0.5], radius_m: wM * 0.5 }
    : { kind: "box", size: bbox };

  return {
    id: opts.componentId,
    parent_id: null,
    name: `${entry.name} (${variant.variant_id})`,
    category: entry.layer,
    structural_tier: "subsurface_foundation",
    layer_group: "Subsurface & Foundation",
    material_family: entry.material.family,
    visible: true,
    locked: false,
    geometry,
    transform: { position: pos, rotation_deg: rot, scale: [1, 1, 1] },
    material: {
      name: `${universal.material.grade} (${universal.material.finish})`,
      color: entry.appearance.color,
      roughness: entry.appearance.roughness,
      metalness: entry.appearance.metalness,
    },
    quantity: { included: entry.included_in_qty },
    metadata: {
      source: "universal_geotech_catalog",
      catalog_id: opts.catalogId,
      variant_id: variant.variant_id,
      hardware_profile: entry.profile,
    },
    universal,
  };
}
