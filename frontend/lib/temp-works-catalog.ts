import tempWorksJson from "./temp-works-catalog.generated.json";
import type { EditableModelComponent } from "./types";
import { computeHardwareVolumeAndMass, resolveEffectiveProfile, type UniversalComponentData } from "./universal-component";

export interface TempWorkVariant {
  variant_id: string;
  label: string;
  material_family: UniversalComponentData["material"]["family"];
  install_day: number;
  removal_day: number;
  geometry: UniversalComponentData["geometry"];
  quantities: UniversalComponentData["quantities"];
  universal_template: UniversalComponentData;
}

export interface TempWorkCatalogItem {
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
  variants: TempWorkVariant[];
}

const raw = tempWorksJson as unknown as {
  families: Array<{ id: string; label: string; discipline: string }>;
  items: TempWorkCatalogItem[];
};

export const TEMP_WORKS_FAMILIES = raw.families;
export const TEMP_WORKS_CATALOG_ITEMS = raw.items;

export function getTempWorkCatalogItem(catalogId: string): TempWorkCatalogItem | undefined {
  return TEMP_WORKS_CATALOG_ITEMS.find((it) => it.catalog_id === catalogId);
}

export function buildTempWorkComponent(opts: {
  catalogId: string;
  componentId: string;
  variantId?: string | null;
  positionM?: [number, number, number];
}): EditableModelComponent {
  const entry = getTempWorkCatalogItem(opts.catalogId);
  if (!entry) throw new Error(`Unknown temp_works catalog_id: ${opts.catalogId}`);
  const variant =
    (opts.variantId ? entry.variants.find((v) => v.variant_id === opts.variantId) : undefined) ?? entry.variants[0];

  const tpl = structuredClone(variant.universal_template) as UniversalComponentData;
  tpl.geometry.profile = resolveEffectiveProfile(tpl.geometry.profile || entry.profile, opts.catalogId, variant.variant_id);
  const pos = opts.positionM ?? [0, 0, 0];
  tpl.identity.component_id = opts.componentId;
  tpl.placement.position_m = pos;

  const qty = computeHardwareVolumeAndMass(tpl.geometry, tpl.material.density_kg_m3, tpl.quantities.count);
  tpl.quantities.length_m = qty.length_m;
  tpl.quantities.area_m2 = qty.area_m2;
  tpl.quantities.volume_m3 = qty.volume_m3;
  tpl.quantities.mass_kg = qty.mass_kg;

  const lenM = Math.max(0.2, (tpl.geometry.length_mm ?? 2000) / 1000);
  const widM = Math.max(0.2, (tpl.geometry.width_mm ?? 1000) / 1000);
  const hgtM = Math.max(0.2, (tpl.geometry.height_mm ?? 2400) / 1000);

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
      roughness: entry.appearance.metalness > 0 ? entry.appearance.roughness : 0.5,
      metalness: entry.appearance.metalness,
    },
    transform: { position: pos, rotation_deg: [0, 0, 0], scale: [1, 1, 1] },
    geometry: { kind: "box", size: [lenM, widM, hgtM] },
    visible: true,
    locked: false,
    parent_id: null,
    metadata: {
      catalog_id: entry.catalog_id,
      variant_id: variant.variant_id,
      family: entry.family,
      is_temporary: true,
      install_day: variant.install_day,
      removal_day: variant.removal_day,
    },
    universal: tpl,
  };
}
