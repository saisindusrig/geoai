import structuralJson from "./structural-catalog.generated.json";
import type { EditableModelComponent } from "./types";
import {
  computeHardwareVolumeAndMass,
  computeStructuralSectionProperties,
  resolveEffectiveProfile,
  type UniversalComponentData,
} from "./universal-component";

export interface StructuralVariant {
  variant_id: string;
  label: string;
  width_mm?: number | null;
  height_mm?: number | null;
  thickness_mm?: number | null;
  diameter_mm?: number | null;
  length_mm?: number | null;
  outer_diameter_mm?: number | null;
  wall_thickness_mm?: number | null;
  flange_width_mm?: number | null;
  web_thickness_mm?: number | null;
  flange_thickness_mm?: number | null;
  start_depth_mm?: number | null;
  end_depth_mm?: number | null;
  leg_width_mm?: number | null;
  bolt_count?: number | null;
  weld_leg_mm?: number | null;
  grade?: string;
  yield_strength_mpa?: number | null;
}

export interface StructuralCatalogItem {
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
  variants: StructuralVariant[];
}

const raw = structuralJson as {
  families: Array<{ id: string; label: string; discipline: string }>;
  items: StructuralCatalogItem[];
};

export const STRUCTURAL_FAMILIES = raw.families;
export const STRUCTURAL_CATALOG_ITEMS = raw.items;

export function getStructuralCatalogItem(catalogId: string): StructuralCatalogItem | undefined {
  return STRUCTURAL_CATALOG_ITEMS.find((it) => it.catalog_id === catalogId);
}

export interface BuildStructuralComponentOptions {
  catalogId: string;
  componentId: string;
  variantId?: string | null;
  positionM?: [number, number, number];
  rotationDeg?: [number, number, number];
  startPtM?: [number, number, number] | null;
  endPtM?: [number, number, number] | null;
  endReleaseI?: "fixed" | "pinned" | "moment_released" | null;
  endReleaseJ?: "fixed" | "pinned" | "moment_released" | null;
  supportRestraint?: "none" | "fixed" | "pinned" | "roller" | null;
  loadUdlKnM?: number | null;
  shellGrid?: [number, number, number][][] | null;
}

export function buildStructuralComponent(opts: BuildStructuralComponentOptions): EditableModelComponent {
  const entry = getStructuralCatalogItem(opts.catalogId);
  if (!entry) throw new Error(`Unknown structural catalog_id: ${opts.catalogId}`);
  const variant =
    (opts.variantId ? entry.variants.find((v) => v.variant_id === opts.variantId) : undefined) ?? entry.variants[0];

  const effProfile = resolveEffectiveProfile(entry.profile, opts.catalogId, variant.variant_id);
  const geom: UniversalComponentData["geometry"] = {
    profile: effProfile,
    section_shape: effProfile,
    width_mm: variant.width_mm ?? null,
    height_mm: variant.height_mm ?? null,
    thickness_mm: variant.thickness_mm ?? null,
    diameter_mm: variant.diameter_mm ?? null,
    length_mm: variant.length_mm ?? null,
    outer_diameter_mm: variant.outer_diameter_mm ?? null,
    wall_thickness_mm: variant.wall_thickness_mm ?? null,
    flange_width_mm: variant.flange_width_mm ?? null,
    web_thickness_mm: variant.web_thickness_mm ?? null,
    flange_thickness_mm: variant.flange_thickness_mm ?? null,
    start_depth_mm: variant.start_depth_mm ?? null,
    end_depth_mm: variant.end_depth_mm ?? null,
    leg_width_mm: variant.leg_width_mm ?? null,
    bolt_count: variant.bolt_count ?? null,
    weld_leg_mm: variant.weld_leg_mm ?? null,
    start_pt_m: opts.startPtM ?? null,
    end_pt_m: opts.endPtM ?? null,
    end_release_i: opts.endReleaseI ?? "fixed",
    end_release_j: opts.endReleaseJ ?? "fixed",
    support_restraint: opts.supportRestraint ?? "none",
    load_udl_kn_m: opts.loadUdlKnM ?? null,
    shell_grid: opts.shellGrid ?? null,
    dimension_source: "standard_catalog",
    modified_from_variant: null,
    custom_note: null,
  };

  const { length_m, area_m2, volume_m3, mass_kg } = computeHardwareVolumeAndMass(
    geom,
    entry.material.density_kg_m3,
    1,
  );
  const secProps = computeStructuralSectionProperties(geom);

  const wM = Math.max(0.05, (geom.width_mm ?? geom.outer_diameter_mm ?? geom.diameter_mm ?? 300) / 1000);
  const hM = Math.max(0.05, (geom.height_mm ?? geom.outer_diameter_mm ?? geom.diameter_mm ?? 400) / 1000);
  const tM = Math.max(0.02, (geom.thickness_mm ?? length_m * 1000) / 1000);
  const bbox: [number, number, number] = [Number(wM.toFixed(4)), Number(hM.toFixed(4)), Number(tM.toFixed(4))];
  const pos = opts.positionM ?? [0, 0, 0];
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
      grade: variant.grade ?? "Structural Grade",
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
        { id: "node_i", label: "Start Node", role: "end_i", local_m: [0, 0, -length_m / 2], normal_local: [0, 0, -1], interface_type: entry.profile },
        { id: "node_j", label: "End Node", role: "end_j", local_m: [0, 0, length_m / 2], normal_local: [0, 0, 1], interface_type: entry.profile },
      ],
    },
    connections: {
      attachment_points: ["node_i", "node_j"],
      host_component_id: null,
      compatible_interfaces: [...entry.compatible_interfaces],
      constraints: [],
    },
    engineering: {
      yield_strength_mpa: variant.yield_strength_mpa ?? null,
      standards: [...entry.standards],
      source_type: "standard_catalog",
      evidence: `Plan 04 Structural section (${variant.label}, A=${secProps.A_m2} m2)`,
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
        SectionShape: entry.profile,
        AreaM2: secProps.A_m2,
        IyM4: secProps.Iy_m4,
        IzM4: secProps.Iz_m4,
      },
      requested_lod: 400,
      achieved_lod: 400,
      uniformat_code: entry.uniformat_code,
      uniclass_code: entry.uniclass_code,
    },
    visualization: {
      appearance: { ...entry.appearance },
      simplified_proxy: { kind: "box", size_m: bbox },
      xray_layer: { structural_tier: "primary_structure", layer_group: "Primary Structural Frame" },
      detail_zoom_threshold_m: 25,
    },
    construction: {
      installation_stage: "primary_frame_erection",
      assembly_id: null,
      assembly_role: null,
      parent_id: null,
    },
  };

  return {
    id: opts.componentId,
    parent_id: null,
    name: variant.label,
    category: entry.default_category,
    structural_tier: "primary_structure",
    layer_group: "Primary Structural Frame",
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
      source: "universal_structural_catalog",
      catalog_id: opts.catalogId,
      variant_id: variant.variant_id,
      section_shape: entry.profile,
    },
    universal,
  };
}
