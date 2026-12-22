import type { EditableModelComponent } from "@/lib/types";
import {
  computeHardwareVolumeAndMass,
  type UniversalComponentData,
  type UniversalMaterialFamily,
  type UniversalSnapPoint,
} from "@/lib/universal-component";
import hardwareData from "./hardware-catalog.generated.json";

export interface HardwareFamilyMeta {
  id: string;
  label: string;
  discipline: string;
}

export interface HardwareVariant {
  variant_id: string;
  label: string;
  diameter_mm?: number | null;
  length_mm?: number | null;
  thickness_mm?: number | null;
  width_mm?: number | null;
  height_mm?: number | null;
  thread_pitch_mm?: number | null;
  head_width_mm?: number | null;
  head_height_mm?: number | null;
  outer_diameter_mm?: number | null;
  inner_diameter_mm?: number | null;
  nut_height_mm?: number | null;
  grade?: string;
  tensile_strength_mpa?: number | null;
  yield_strength_mpa?: number | null;
  proof_load_kn?: number | null;
  shear_capacity_kn?: number | null;
  hole_dia_mm?: number | null;
  hole_rows?: number | null;
  hole_cols?: number | null;
  pitch_x_mm?: number | null;
  pitch_y_mm?: number | null;
}

export interface HardwareCatalogItem {
  catalog_id: string;
  name: string;
  family: string;
  profile: string;
  standards: string[];
  variants: HardwareVariant[];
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
  structural_tier: "internal_structural_detail" | "primary_structural_core";
  installation_stage: string;
  head_type?: string | null;
  drive_type?: string | null;
}

export const HARDWARE_FAMILIES = hardwareData.families as HardwareFamilyMeta[];
export const HARDWARE_CATALOG_ITEMS = hardwareData.items as HardwareCatalogItem[];

export function getHardwareCatalogItem(catalogId: string): HardwareCatalogItem | undefined {
  return HARDWARE_CATALOG_ITEMS.find((item) => item.catalog_id === catalogId);
}

export function searchHardwareCatalog(opts: { family?: string; query?: string } = {}): HardwareCatalogItem[] {
  const tokens = (opts.query ?? "").trim().toLowerCase().split(/\s+/).filter(Boolean);
  return HARDWARE_CATALOG_ITEMS.filter((item) => {
    if (opts.family && item.family !== opts.family) return false;
    if (tokens.length === 0) return true;
    const haystack = [
      item.catalog_id,
      item.name,
      item.family,
      ...item.standards,
      ...item.variants.map((v) => v.variant_id),
    ]
      .join(" ")
      .toLowerCase();
    return tokens.every((tok) => haystack.includes(tok));
  });
}

export function computeSnapPoints(
  profile: string,
  geom: UniversalComponentData["geometry"],
): UniversalSnapPoint[] {
  if (profile === "steel_plate") {
    const wM = (geom.width_mm ?? 300) / 1000;
    const hM = (geom.height_mm ?? 300) / 1000;
    const tM = (geom.thickness_mm ?? 16) / 1000;
    const rows = Math.min(256, Math.max(1, Math.round(geom.hole_rows ?? 2)));
    const cols = Math.min(Math.floor(256 / rows), Math.max(1, Math.round(geom.hole_cols ?? 2)));
    const px = (geom.pitch_x_mm ?? wM * 1000 * 0.6) / 1000;
    const py = (geom.pitch_y_mm ?? hM * 1000 * 0.6) / 1000;
    const snaps: UniversalSnapPoint[] = [
      {
        id: "top-center",
        label: "Plate Top Center",
        role: "host_face",
        local_m: [0, 0, Number((tM * 0.5).toFixed(5))],
        normal_local: [0, 0, 1],
        interface_type: "steel_plate",
      },
      {
        id: "bot-center",
        label: "Plate Bottom Center",
        role: "host_face",
        local_m: [0, 0, Number((-tM * 0.5).toFixed(5))],
        normal_local: [0, 0, -1],
        interface_type: "steel_plate",
      },
    ];
    for (let r = 0; r < rows; r++) {
      for (let c = 0; c < cols; c++) {
        const ox = (c - (cols - 1) / 2) * px;
        const oy = (r - (rows - 1) / 2) * py;
        snaps.push({
          id: `hole-r${r + 1}c${c + 1}-top`,
          label: `Hole R${r + 1}C${c + 1} Top`,
          role: "bolt_hole",
          local_m: [Number(ox.toFixed(5)), Number(oy.toFixed(5)), Number((tM * 0.5).toFixed(5))],
          normal_local: [0, 0, 1],
          interface_type: "bolt_hole",
        });
        snaps.push({
          id: `hole-r${r + 1}c${c + 1}-bot`,
          label: `Hole R${r + 1}C${c + 1} Bottom`,
          role: "bolt_hole",
          local_m: [Number(ox.toFixed(5)), Number(oy.toFixed(5)), Number((-tM * 0.5).toFixed(5))],
          normal_local: [0, 0, -1],
          interface_type: "bolt_hole",
        });
      }
    }
    return snaps;
  }
  if (["hex_bolt", "tc_bolt", "anchor_bolt", "screw", "socket_screw", "anchor"].includes(profile)) {
    const lM = (geom.length_mm ?? 70) / 1000;
    return [
      {
        id: "bearing-plane",
        label: "Head Bearing Plane",
        role: "mate_plane",
        local_m: [0, 0, Number((lM * 0.5).toFixed(5))],
        normal_local: [0, 0, -1],
        interface_type: "bolt_hole",
      },
      {
        id: "shank-tip",
        label: "Shank Tip",
        role: "axis_end",
        local_m: [0, 0, Number((-lM * 0.5).toFixed(5))],
        normal_local: [0, 0, -1],
        interface_type: "nut",
      },
    ];
  }
  if (["hex_nut", "lock_nut", "flat_washer", "lock_washer", "gasket"].includes(profile)) {
    const hM = (geom.nut_height_mm ?? geom.thickness_mm ?? 10) / 1000;
    return [
      {
        id: "mate-bottom",
        label: "Bottom Mating Face",
        role: "mate_plane",
        local_m: [0, 0, Number((-hM * 0.5).toFixed(5))],
        normal_local: [0, 0, -1],
        interface_type: "bolt_hole",
      },
      {
        id: "mate-top",
        label: "Top Mating Face",
        role: "mate_plane",
        local_m: [0, 0, Number((hM * 0.5).toFixed(5))],
        normal_local: [0, 0, 1],
        interface_type: "bolt_hole",
      },
    ];
  }
  return [
    {
      id: "origin",
      label: "Component Origin",
      role: "attachment",
      local_m: [0, 0, 0],
      normal_local: [0, 0, 1],
      interface_type: "generic",
    },
  ];
}

export function computeHardwareBoundingBoxM(
  profile: string,
  geom: UniversalComponentData["geometry"],
): [number, number, number] {
  if (profile === "steel_plate") {
    return [
      Math.max(0.02, Number(((geom.width_mm ?? 300) / 1000).toFixed(4))),
      Math.max(0.02, Number(((geom.height_mm ?? 300) / 1000).toFixed(4))),
      Math.max(0.004, Number(((geom.thickness_mm ?? 16) / 1000).toFixed(4))),
    ];
  }
  if (profile === "unistrut_channel" || profile === "clamp") {
    return [
      Math.max(0.02, Number(((geom.length_mm ?? 1000) / 1000).toFixed(4))),
      Math.max(0.02, Number(((geom.width_mm ?? 41) / 1000).toFixed(4))),
      Math.max(0.02, Number(((geom.height_mm ?? 41) / 1000).toFixed(4))),
    ];
  }
  if (["flat_washer", "lock_washer", "sealing_washer", "gasket", "shim_pack"].includes(profile)) {
    const odM = Math.max(0.01, Number((((geom.outer_diameter_mm ?? geom.width_mm ?? 37)) / 1000).toFixed(4)));
    const tM = Math.max(0.002, Number(((geom.thickness_mm ?? 4) / 1000).toFixed(4)));
    return [odM, odM, tM];
  }
  if (["hex_nut", "lock_nut", "channel_nut"].includes(profile)) {
    const sM = Math.max(0.01, Number((((geom.head_width_mm ?? 30) / 1000) * 1.155).toFixed(4)));
    const mM = Math.max(0.005, Number(((geom.nut_height_mm ?? 18) / 1000).toFixed(4)));
    return [sM, sM, mM];
  }
  const dMm = geom.diameter_mm ?? 20;
  const sM = Math.max(0.01, Number((((geom.head_width_mm ?? dMm * 1.55) / 1000) * 1.155).toFixed(4)));
  const hhM = (geom.head_height_mm ?? dMm * 0.65) / 1000;
  const lM = (geom.length_mm ?? 70) / 1000;
  return [sM, sM, Math.max(0.015, Number((lM + hhM).toFixed(4)))];
}

export interface BuildHardwareComponentOptions {
  catalogId: string;
  componentId: string;
  variantId?: string | null;
  positionM?: [number, number, number];
  rotationDeg?: [number, number, number];
  customDimensions?: Partial<UniversalComponentData["geometry"]> | null;
  customMaterial?: Partial<UniversalComponentData["material"]> | null;
  customNote?: string | null;
  hostComponentId?: string | null;
  assemblyId?: string | null;
  assemblyRole?: string | null;
  parentId?: string | null;
  count?: number;
  nameOverride?: string | null;
  requestedLod?: number;
}

export const DIM_KEYS = [
  "diameter_mm",
  "length_mm",
  "thickness_mm",
  "width_mm",
  "height_mm",
  "thread_pitch_mm",
  "head_width_mm",
  "head_height_mm",
  "outer_diameter_mm",
  "inner_diameter_mm",
  "nut_height_mm",
  "hole_dia_mm",
  "hole_rows",
  "hole_cols",
  "pitch_x_mm",
  "pitch_y_mm",
] as const;

export function buildHardwareComponent(opts: BuildHardwareComponentOptions): EditableModelComponent {
  const entry = getHardwareCatalogItem(opts.catalogId);
  if (!entry) {
    throw new Error(`Unknown hardware catalog_id: ${opts.catalogId}`);
  }
  const variant =
    (opts.variantId ? entry.variants.find((v) => v.variant_id === opts.variantId) : undefined) ?? entry.variants[0];

  const geom: UniversalComponentData["geometry"] = {
    profile: entry.profile,
    head_type: entry.head_type ?? null,
    drive_type: entry.drive_type ?? null,
    dimension_source: "standard_catalog",
    modified_from_variant: null,
    custom_note: null,
  };
  for (const key of DIM_KEYS) {
    const val = variant[key];
    if (val !== undefined && val !== null) {
      (geom as Record<string, unknown>)[key] = val;
    }
  }

  let isCustom = false;
  if (opts.customDimensions) {
    for (const key of DIM_KEYS) {
      const val = opts.customDimensions[key];
      if (val !== undefined && val !== null && variant[key] !== val) {
        (geom as Record<string, unknown>)[key] = val;
        isCustom = true;
      }
    }
    if (isCustom) {
      geom.dimension_source = "custom";
      geom.modified_from_variant = variant.variant_id;
      geom.custom_note = opts.customNote ?? "User-modified parametric dimension";
    }
  }

  const material: UniversalComponentData["material"] = {
    material_id: opts.customMaterial?.material_id ?? entry.material.material_id,
    family: opts.customMaterial?.family ?? entry.material.family,
    grade: opts.customMaterial?.grade ?? variant.grade ?? "Standard",
    standard: opts.customMaterial?.standard ?? entry.material.standard,
    density_kg_m3: opts.customMaterial?.density_kg_m3 ?? entry.material.density_kg_m3,
    finish: opts.customMaterial?.finish ?? entry.material.finish,
  };

  const count = opts.count ?? 1;
  const position = opts.positionM ?? [0, 0, 0];
  const rotation = opts.rotationDeg ?? [0, 0, 0];
  const snaps = computeSnapPoints(entry.profile, geom);
  const bbox = computeHardwareBoundingBoxM(entry.profile, geom);
  const { length_m, area_m2, volume_m3, mass_kg } = computeHardwareVolumeAndMass(
    geom,
    material.density_kg_m3,
    count,
  );

  const universal: UniversalComponentData = {
    identity: {
      component_id: opts.componentId,
      catalog_id: opts.catalogId,
      family: entry.family,
      variant: variant.variant_id,
      revision: 1,
    },
    geometry: geom,
    material,
    placement: {
      position_m: position,
      rotation_deg: rotation,
      scale: [1, 1, 1],
      local_axes: { x: [1, 0, 0], y: [0, 1, 0], z: [0, 0, 1] },
      snap_points: snaps,
    },
    connections: {
      attachment_points: snaps.map((s) => s.id),
      host_component_id: opts.hostComponentId ?? null,
      compatible_interfaces: [...entry.compatible_interfaces],
      constraints: [],
    },
    engineering: {
      yield_strength_mpa: variant.yield_strength_mpa ?? null,
      tensile_strength_mpa: variant.tensile_strength_mpa ?? null,
      proof_load_kn: variant.proof_load_kn ?? null,
      shear_capacity_kn: variant.shear_capacity_kn ?? null,
      standards: [...entry.standards],
      source_type: isCustom ? "custom" : "standard_catalog",
      evidence: isCustom
        ? `Custom override from ${variant.variant_id} (${geom.custom_note})`
        : `Standard catalog dimensions (${entry.standards.join(", ")})`,
      engineering_status: isCustom
        ? "custom_dimension_unverified"
        : "catalog_standard_unverified_project",
    },
    quantities: {
      count,
      length_m,
      area_m2,
      volume_m3,
      mass_kg,
      unit: "nos",
      included: true,
    },
    bim: {
      ifc_entity: entry.ifc_entity,
      ifc_predefined_type: entry.ifc_predefined_type,
      properties: {
        Standard: entry.standards.join(", "),
        Variant: variant.variant_id,
        Grade: material.grade,
        DimensionSource: geom.dimension_source,
      },
      requested_lod: opts.requestedLod ?? 400,
      achieved_lod: 400,
      uniformat_code: entry.uniformat_code,
      uniclass_code: entry.uniclass_code,
    },
    visualization: {
      appearance: { ...entry.appearance },
      simplified_proxy: { kind: "box", size_m: bbox },
      xray_layer: {
        structural_tier: entry.structural_tier,
        layer_group:
          entry.structural_tier === "internal_structural_detail"
            ? "Internal Structural Detail"
            : "Primary Structural Core",
      },
      detail_zoom_threshold_m: 20,
    },
    construction: {
      installation_stage: entry.installation_stage,
      assembly_id: opts.assemblyId ?? null,
      assembly_role: opts.assemblyRole ?? null,
      parent_id: opts.parentId ?? null,
    },
  };

  const name =
    opts.nameOverride ??
    (isCustom ? `${entry.name} (Custom)` : `${entry.name} (${variant.variant_id})`);

  return {
    id: opts.componentId,
    parent_id: opts.parentId ?? null,
    name,
    category: entry.layer,
    structural_tier: entry.structural_tier,
    layer_group: universal.visualization.xray_layer.layer_group,
    material_family: material.family,
    visible: true,
    locked: false,
    geometry: { kind: "box", size: bbox },
    transform: {
      position: position.map((v) => Number(v.toFixed(5))) as [number, number, number],
      rotation_deg: rotation.map((v) => Number(v.toFixed(3))) as [number, number, number],
      scale: [1, 1, 1],
    },
    material: {
      name: `${material.grade} (${material.finish})`,
      color: entry.appearance.color,
      roughness: entry.appearance.roughness,
      metalness: entry.appearance.metalness,
    },
    quantity: { included: true },
    metadata: {
      source: "universal_hardware_catalog",
      catalog_id: opts.catalogId,
      variant_id: variant.variant_id,
      hardware_profile: entry.profile,
      fastener_spec: `${entry.name} ${variant.variant_id}`,
      bolt_dia_mm: geom.diameter_mm ?? null,
      bolt_grade: material.grade,
      steel_plate_kg: entry.profile === "steel_plate" ? mass_kg : null,
      assembly_id: opts.assemblyId ?? null,
      assembly_role: opts.assemblyRole ?? null,
    },
    universal,
  };
}

/** Recompute quantities, snap points, bounding box, and custom provenance on an edited hardware component. */
export function syncUniversalComponentEdits(component: EditableModelComponent): EditableModelComponent {
  if (!component.universal?.geometry || !component.universal?.identity || !component.universal?.quantities || !component.universal?.material) {
    return component;
  }
  const u = structuredClone(component.universal);
  const { length_m, area_m2, volume_m3, mass_kg } = computeHardwareVolumeAndMass(
    u.geometry,
    u.material.density_kg_m3,
    u.quantities.count,
  );
  u.quantities.length_m = length_m;
  u.quantities.area_m2 = area_m2;
  u.quantities.volume_m3 = volume_m3;
  u.quantities.mass_kg = mass_kg;

  const entry = getHardwareCatalogItem(u.identity.catalog_id);
  const baseVariant = entry?.variants.find((v) => v.variant_id === u.identity.variant);
  let isCustom = u.geometry.dimension_source === "custom";
  if (baseVariant) {
    isCustom = DIM_KEYS.some((k) => {
      const curr = u.geometry[k];
      const base = baseVariant[k];
      return curr !== undefined && curr !== null && base !== undefined && base !== null && curr !== base;
    });
  }
  if (isCustom) {
    u.geometry.dimension_source = "custom";
    u.geometry.modified_from_variant = u.geometry.modified_from_variant ?? u.identity.variant;
    if (u.engineering) {
      u.engineering.source_type = "custom";
      u.engineering.engineering_status = "custom_dimension_unverified";
      u.engineering.evidence = `Custom override from ${u.geometry.modified_from_variant} (${u.geometry.custom_note ?? "user edited"})`;
    }
  }
  delete u.cad;
  delete u.quantities.surface_area_m2;
  if (u.placement) {
    u.placement.scale = [...component.transform.scale];
  }
  if (!entry) {
    // Discipline-specific snap points and proxy dimensions belong to their builder.
    if (u.placement) {
      u.placement.rotation_deg = [...component.transform.rotation_deg];
      if (!u.geometry?.centerline_m && !u.geometry?.shell_grid && !u.geometry?.elevation_grid) {
        u.placement.position_m = [...component.transform.position];
      }
    }
    return { ...component, universal: u };
  }
  const snapPoints = computeSnapPoints(u.geometry.profile, u.geometry);
  if (u.placement) {
    u.placement.snap_points = snapPoints;
    u.placement.position_m = [...component.transform.position] as [number, number, number];
    u.placement.rotation_deg = [...component.transform.rotation_deg] as [number, number, number];
  }
  if (u.connections) {
    u.connections.attachment_points = snapPoints.map(snap => snap.id);
  }
  const bbox = computeHardwareBoundingBoxM(u.geometry.profile, u.geometry);
  if (u.visualization) {
    u.visualization.simplified_proxy = { kind: "box", size_m: bbox };
  }

  return {
    ...component,
    geometry: { kind: "box", size: bbox },
    material: {
      ...component.material,
      name: `${u.material.grade} (${u.material.finish})`,
    },
    metadata: {
      ...component.metadata,
      bolt_dia_mm: u.geometry.diameter_mm ?? null,
      bolt_grade: u.material.grade,
      steel_plate_kg: u.geometry.profile === "steel_plate" ? mass_kg : null,
    },
    universal: u,
  };
}
