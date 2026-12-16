import mepJson from "./mep-catalog.generated.json";
import type { EditableModelComponent } from "./types";
import { computeHardwareVolumeAndMass, type UniversalComponentData } from "./universal-component";

export interface MepVariant {
  variant_id: string;
  label: string;
  width_mm?: number | null;
  height_mm?: number | null;
  thickness_mm?: number | null;
  length_mm?: number | null;
  duct_width_mm?: number | null;
  duct_height_mm?: number | null;
  nominal_dia_mm?: number | null;
  wall_thickness_mm?: number | null;
  insulation_mm?: number | null;
  route_slope_pct?: number | null;
  flow_rate?: number | null;
  flow_rate_unit?: string | null;
  voltage_v?: number | null;
  current_a?: number | null;
  maintenance_clearance_m?: [number, number, number] | null;
  grade?: string;
}

export interface MepCatalogItem {
  catalog_id: string;
  name: string;
  family: string;
  profile: string;
  service_discipline: "HVAC" | "Electrical" | "Plumbing" | "Fire" | "Smart";
  default_system_id: string;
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
  variants: MepVariant[];
}

const raw = mepJson as {
  families: Array<{ id: string; label: string; discipline: string }>;
  items: MepCatalogItem[];
};

export const MEP_FAMILIES = raw.families;
export const MEP_CATALOG_ITEMS = raw.items;

export function getMepCatalogItem(catalogId: string): MepCatalogItem | undefined {
  return MEP_CATALOG_ITEMS.find((it) => it.catalog_id === catalogId);
}

export interface BuildMepComponentOptions {
  catalogId: string;
  componentId: string;
  variantId?: string | null;
  positionM?: [number, number, number];
  rotationDeg?: [number, number, number];
  centerlineM?: [number, number, number][] | null;
  systemId?: string | null;
  floorIndex?: number | null;
}

export function buildMepComponent(opts: BuildMepComponentOptions): EditableModelComponent {
  const entry = getMepCatalogItem(opts.catalogId);
  if (!entry) throw new Error(`Unknown mep catalog_id: ${opts.catalogId}`);
  const variant =
    (opts.variantId ? entry.variants.find((v) => v.variant_id === opts.variantId) : undefined) ?? entry.variants[0];

  const geom: UniversalComponentData["geometry"] = {
    profile: entry.profile,
    width_mm: variant.width_mm ?? null,
    height_mm: variant.height_mm ?? null,
    thickness_mm: variant.thickness_mm ?? null,
    length_mm: variant.length_mm ?? null,
    centerline_m: opts.centerlineM ?? null,
    system_id: opts.systemId ?? entry.default_system_id,
    service_discipline: entry.service_discipline,
    ports: [],
    route_slope_pct: variant.route_slope_pct ?? null,
    duct_width_mm: variant.duct_width_mm ?? null,
    duct_height_mm: variant.duct_height_mm ?? null,
    nominal_dia_mm: variant.nominal_dia_mm ?? null,
    wall_thickness_mm: variant.wall_thickness_mm ?? null,
    insulation_mm: variant.insulation_mm ?? null,
    flow_rate: variant.flow_rate ?? null,
    flow_rate_unit: variant.flow_rate_unit ?? null,
    voltage_v: variant.voltage_v ?? null,
    current_a: variant.current_a ?? null,
    maintenance_clearance_m: variant.maintenance_clearance_m ?? null,
    floor_index: opts.floorIndex ?? 0,
    dimension_source: "standard_catalog",
    modified_from_variant: null,
    custom_note: null,
  };

  const { length_m, area_m2, volume_m3, mass_kg } = computeHardwareVolumeAndMass(
    geom,
    entry.material.density_kg_m3,
    1,
  );

  let pos: [number, number, number] = opts.positionM ?? [0, 0, 1.5];
  let bbox: [number, number, number] = [0.6, 0.6, 0.6];
  if (opts.centerlineM && opts.centerlineM.length >= 2) {
    const xs = opts.centerlineM.map((p) => p[0]);
    const ys = opts.centerlineM.map((p) => p[1]);
    const zs = opts.centerlineM.map((p) => p[2]);
    if (!opts.positionM) {
      pos = [
        Number((0.5 * (Math.min(...xs) + Math.max(...xs))).toFixed(3)),
        Number((0.5 * (Math.min(...ys) + Math.max(...ys))).toFixed(3)),
        Number((0.5 * (Math.min(...zs) + Math.max(...zs))).toFixed(3)),
      ];
    }
    const secW = Math.max(0.08, (geom.duct_width_mm ?? geom.nominal_dia_mm ?? geom.width_mm ?? 200) / 1000);
    const secH = Math.max(0.08, (geom.duct_height_mm ?? geom.nominal_dia_mm ?? geom.height_mm ?? 200) / 1000);
    bbox = [
      Number(Math.max(secW, Math.max(...xs) - Math.min(...xs) + secW * 0.5).toFixed(4)),
      Number(Math.max(secW, Math.max(...ys) - Math.min(...ys) + secW * 0.5).toFixed(4)),
      Number(Math.max(secH, Math.max(...zs) - Math.min(...zs) + secH * 0.5).toFixed(4)),
    ];
  } else {
    bbox = [
      Number(Math.max(0.1, (geom.width_mm ?? geom.duct_width_mm ?? geom.nominal_dia_mm ?? 600) / 1000).toFixed(4)),
      Number(Math.max(0.1, (geom.thickness_mm ?? geom.length_mm ?? 600) / 1000).toFixed(4)),
      Number(Math.max(0.1, (geom.height_mm ?? geom.duct_height_mm ?? geom.nominal_dia_mm ?? 600) / 1000).toFixed(4)),
    ];
  }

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
      grade: variant.grade ?? "MEPF Spec",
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
        { id: "port_1", label: "Service Port", role: "service_port", local_m: [0, 0, 0], normal_local: [1, 0, 0], interface_type: geom.system_id ?? "mep" },
      ],
    },
    connections: {
      attachment_points: ["port_1"],
      host_component_id: null,
      compatible_interfaces: [...entry.compatible_interfaces],
      constraints: [],
    },
    engineering: {
      standards: [...entry.standards],
      source_type: "standard_catalog",
      evidence: `Plan 06 MEPF service (${variant.label}, sys=${geom.system_id})`,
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
        SystemId: geom.system_id,
        ServiceDiscipline: entry.service_discipline,
      },
      requested_lod: 350,
      achieved_lod: 350,
      uniformat_code: entry.uniformat_code,
      uniclass_code: entry.uniclass_code,
    },
    visualization: {
      appearance: { ...entry.appearance },
      simplified_proxy: { kind: "box", size_m: bbox },
      xray_layer: { structural_tier: "mepf_services", layer_group: "MEPF & Smart Infrastructure" },
      detail_zoom_threshold_m: 25,
    },
    construction: {
      installation_stage: "mepf_first_second_fix",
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
    structural_tier: "mepf_services",
    layer_group: "MEPF & Smart Infrastructure",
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
      source: "universal_mep_catalog",
      catalog_id: opts.catalogId,
      variant_id: variant.variant_id,
      system_id: geom.system_id,
      service_discipline: entry.service_discipline,
    },
    universal,
  };
}
