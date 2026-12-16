import archJson from "./arch-catalog.generated.json";
import type { EditableModelComponent } from "./types";
import { computeHardwareVolumeAndMass, type UniversalComponentData } from "./universal-component";

export interface ArchVariant {
  variant_id: string;
  label: string;
  width_mm?: number | null;
  height_mm?: number | null;
  thickness_mm?: number | null;
  length_mm?: number | null;
  opening_width_m?: number | null;
  opening_height_m?: number | null;
  sill_height_m?: number | null;
  mullion_spacing_m?: number | null;
  transom_spacing_m?: number | null;
  pit_depth_m?: number | null;
  headroom_m?: number | null;
  clearance_envelope_m?: [number, number, number] | null;
  roof_pitch_deg?: number | null;
  wall_layers?: Array<Record<string, unknown>> | null;
  grade?: string;
}

export interface ArchCatalogItem {
  catalog_id: string;
  name: string;
  family: string;
  profile: string;
  discipline: string;
  registry_ids: string[];
  standards: string[];
  ifc_entity: string;
  ifc_predefined_type?: string | null;
  uniformat_code: string;
  uniclass_code: string;
  default_layer: string;
  default_category: string;
  unit: string;
  included_in_qty: boolean;
  compatible_interfaces: string[];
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
  variants: ArchVariant[];
}

const raw = archJson as {
  families: Array<{ id: string; label: string; discipline: string }>;
  items: ArchCatalogItem[];
};

export const ARCH_FAMILIES = raw.families;
export const ARCH_CATALOG_ITEMS = raw.items;

export function getArchCatalogItem(catalogId: string): ArchCatalogItem | undefined {
  return ARCH_CATALOG_ITEMS.find((it) => it.catalog_id === catalogId);
}

export interface BuildArchComponentOptions {
  catalogId: string;
  componentId: string;
  variantId?: string | null;
  positionM?: [number, number, number];
  rotationDeg?: [number, number, number];
  hostComponentId?: string | null;
  floorIndex?: number | null;
  roomName?: string | null;
  roomZone?: string | null;
}

export function buildArchComponent(opts: BuildArchComponentOptions): EditableModelComponent {
  const entry = getArchCatalogItem(opts.catalogId);
  if (!entry) throw new Error(`Unknown arch catalog_id: ${opts.catalogId}`);
  const variant =
    (opts.variantId ? entry.variants.find((v) => v.variant_id === opts.variantId) : undefined) ?? entry.variants[0];

  const geom: UniversalComponentData["geometry"] = {
    profile: entry.profile,
    width_mm: variant.opening_width_m ? variant.opening_width_m * 1000 : variant.width_mm ?? null,
    height_mm: variant.opening_height_m ? variant.opening_height_m * 1000 : variant.height_mm ?? null,
    thickness_mm: variant.thickness_mm ?? null,
    length_mm: variant.opening_width_m ? variant.opening_width_m * 1000 : variant.length_mm ?? null,
    wall_layers: variant.wall_layers ?? null,
    hosted_openings: [],
    opening_width_m: variant.opening_width_m ?? null,
    opening_height_m: variant.opening_height_m ?? null,
    sill_height_m: variant.sill_height_m ?? null,
    floor_index: opts.floorIndex ?? 0,
    room_name: opts.roomName ?? null,
    room_zone: opts.roomZone ?? null,
    mullion_spacing_m: variant.mullion_spacing_m ?? null,
    transom_spacing_m: variant.transom_spacing_m ?? null,
    pit_depth_m: variant.pit_depth_m ?? null,
    headroom_m: variant.headroom_m ?? null,
    clearance_envelope_m: variant.clearance_envelope_m ?? null,
    roof_pitch_deg: variant.roof_pitch_deg ?? null,
    dimension_source: "standard_catalog",
    modified_from_variant: null,
    custom_note: null,
  };

  const { length_m, area_m2, volume_m3, mass_kg } = computeHardwareVolumeAndMass(
    geom,
    entry.material.density_kg_m3,
    1,
  );
  geom.net_area_m2 = area_m2;

  const isVerticalElem = [
    "masonry_wall",
    "drywall_partition",
    "curtain_wall",
    "cladding_panel",
    "louver_screen",
    "door_assembly",
    "window_assembly",
    "railing_guard",
  ].includes(entry.profile);
  const sx = Math.max(0.05, ((geom.length_mm ?? geom.width_mm ?? 3000) as number) / 1000);
  const sy = isVerticalElem
    ? Math.max(0.03, ((geom.thickness_mm ?? 150) as number) / 1000)
    : Math.max(0.05, ((geom.length_mm ?? geom.height_mm ?? 3000) as number) / 1000);
  const sz = isVerticalElem
    ? Math.max(0.05, ((geom.height_mm ?? 3000) as number) / 1000)
    : Math.max(0.02, ((geom.thickness_mm ?? geom.height_mm ?? 150) as number) / 1000);
  const bbox: [number, number, number] = [Number(sx.toFixed(4)), Number(sy.toFixed(4)), Number(sz.toFixed(4))];
  const pos = opts.positionM ?? [0, 0, Number((sz * 0.5).toFixed(3))];
  const rot = opts.rotationDeg ?? [0, 0, 0];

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
      grade: variant.grade ?? "Architectural Spec",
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
        { id: "origin", label: "Element Reference", role: "host_face", local_m: [0, 0, 0], normal_local: [0, 0, 1], interface_type: entry.profile },
      ],
    },
    connections: {
      attachment_points: ["origin"],
      host_component_id: opts.hostComponentId ?? null,
      compatible_interfaces: [...entry.compatible_interfaces],
      constraints: [],
    },
    engineering: {
      standards: [...entry.standards],
      source_type: "standard_catalog",
      evidence: `Plan 05 Architectural assembly (${variant.label})`,
      engineering_status: "catalog_standard_unverified_project",
      missing_evidence: [],
    },
    quantities: {
      count: 1,
      length_m,
      area_m2,
      volume_m3,
      mass_kg,
      unit: entry.unit,
      included: entry.included_in_qty,
    },
    bim: {
      ifc_entity: entry.ifc_entity,
      ifc_predefined_type: entry.ifc_predefined_type,
      properties: {
        Standard: entry.standards.join(", "),
        Variant: variant.variant_id,
        NetAreaM2: area_m2,
        FloorIndex: opts.floorIndex ?? 0,
      },
      requested_lod: 350,
      achieved_lod: 350,
      uniformat_code: entry.uniformat_code,
      uniclass_code: entry.uniclass_code,
    },
    visualization: {
      appearance: { ...entry.appearance },
      simplified_proxy: { kind: "box", size_m: bbox },
      xray_layer: { structural_tier: "outer_envelope_finishes", layer_group: "Architecture & Envelope" },
      detail_zoom_threshold_m: 25,
    },
    construction: {
      installation_stage: "envelope_and_fitout",
      assembly_id: null,
      assembly_role: null,
      parent_id: opts.hostComponentId ?? null,
    },
  };

  return {
    id: opts.componentId,
    parent_id: opts.hostComponentId ?? null,
    name: variant.label,
    category: entry.default_category,
    structural_tier: "outer_envelope_finishes",
    layer_group: "Architecture & Envelope",
    material_family: entry.material.family,
    visible: true,
    locked: false,
    transform: { position: pos, rotation_deg: rot, scale: [1, 1, 1] },
    geometry: { kind: "box", size: bbox },
    material: {
      name: `${universal.material.grade} (${universal.material.finish})`,
      color: entry.appearance.color,
      roughness: entry.appearance.roughness,
      metalness: entry.appearance.metalness,
    },
    quantity: { included: entry.included_in_qty },
    metadata: {
      source: "universal_arch_catalog",
      catalog_id: opts.catalogId,
      variant_id: variant.variant_id,
      floor_index: opts.floorIndex ?? 0,
    },
    universal,
  };
}
