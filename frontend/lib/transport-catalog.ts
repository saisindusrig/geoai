import transportJson from "./transport-catalog.generated.json";
import type { EditableModelComponent } from "./types";
import { computeHardwareVolumeAndMass, type UniversalComponentData } from "./universal-component";

export interface TransportVariant {
  variant_id: string;
  label: string;
  material_family: UniversalComponentData["material"]["family"];
  geometry: UniversalComponentData["geometry"];
  quantities: UniversalComponentData["quantities"];
  universal_template: UniversalComponentData;
}

export interface TransportCatalogItem {
  catalog_id: string;
  family: string;
  discipline: string;
  name: string;
  profile: string;
  category: string;
  structural_tier: EditableModelComponent["structural_tier"];
  layer_group: string;
  ifc_entity: string;
  ifc_predefined_type?: string | null;
  uniformat_code: string;
  uniclass_code: string;
  coverage_registry_ids: string[];
  standards: string[];
  material: {
    material_id: string;
    family: UniversalComponentData["material"]["family"];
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
  variants: TransportVariant[];
}

const raw = transportJson as unknown as {
  families: Array<{ id: string; label: string; discipline: string }>;
  items: TransportCatalogItem[];
};

export const TRANSPORT_FAMILIES = raw.families;
export const TRANSPORT_CATALOG_ITEMS = raw.items;

export function getTransportCatalogItem(catalogId: string): TransportCatalogItem | undefined {
  return TRANSPORT_CATALOG_ITEMS.find((it) => it.catalog_id === catalogId);
}

export interface BuildTransportComponentOptions {
  catalogId: string;
  componentId: string;
  variantId?: string | null;
  positionM?: [number, number, number];
  rotationDeg?: [number, number, number];
  stationM?: number | null;
  superelevationPct?: number | null;
}

export function buildTransportComponent(opts: BuildTransportComponentOptions): EditableModelComponent {
  const entry = getTransportCatalogItem(opts.catalogId);
  if (!entry) throw new Error(`Unknown transport catalog_id: ${opts.catalogId}`);
  const variant =
    (opts.variantId ? entry.variants.find((v) => v.variant_id === opts.variantId) : undefined) ?? entry.variants[0];

  const tpl = structuredClone(variant.universal_template) as UniversalComponentData;
  const pos = opts.positionM ?? [0, 0, 0];
  const rot = opts.rotationDeg ?? [0, 0, 0];
  tpl.identity.component_id = opts.componentId;
  tpl.placement.position_m = pos;
  tpl.placement.rotation_deg = rot;
  if (opts.stationM != null) tpl.geometry.station_m = opts.stationM;
  if (opts.superelevationPct != null) tpl.geometry.superelevation_pct = opts.superelevationPct;

  const qty = computeHardwareVolumeAndMass(tpl.geometry, tpl.material.density_kg_m3, tpl.quantities.count);
  tpl.quantities.length_m = qty.length_m;
  tpl.quantities.area_m2 = qty.area_m2;
  tpl.quantities.volume_m3 = qty.volume_m3;
  tpl.quantities.mass_kg = qty.mass_kg;

  const lenM = Math.max(0.2, (tpl.geometry.length_mm ?? 10000) / 1000);
  const widM = Math.max(0.2, (tpl.geometry.width_mm ?? 6000) / 1000);
  const hgtM = Math.max(0.2, (tpl.geometry.height_mm ?? tpl.geometry.thickness_mm ?? 1000) / 1000);

  return {
    id: opts.componentId,
    name: `${entry.name} (${variant.variant_id})`,
    category: entry.category,
    structural_tier: entry.structural_tier,
    layer_group: entry.layer_group,
    material_family: variant.material_family,
    material: {
      name: entry.material.finish || variant.label,
      color: entry.appearance.color,
      roughness: entry.appearance.roughness,
      metalness: entry.appearance.metalness,
    },
    transform: {
      position: pos,
      rotation_deg: rot,
      scale: [1, 1, 1],
    },
    geometry: {
      kind: "box",
      size: [lenM, widM, hgtM],
    },
    visible: true,
    locked: false,
    parent_id: null,
    metadata: {
      catalog_id: entry.catalog_id,
      variant_id: variant.variant_id,
      family: entry.family,
      profile: entry.profile,
      station_m: opts.stationM ?? null,
    },
    universal: tpl,
  };
}
