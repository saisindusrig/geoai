import type { EditableModelComponent } from "@/lib/types";
import {
  computeHardwareVolumeAndMass,
  resolveEffectiveProfile,
  type UniversalComponentData,
  type UniversalMaterialFamily,
} from "@/lib/universal-component";
import detailingData from "./detailing-catalog.generated.json";

export interface DetailingFamilyMeta {
  id: string;
  label: string;
  discipline: string;
}

export interface DetailingVariant {
  variant_id: string;
  label: string;
  diameter_mm?: number | null;
  length_mm?: number | null;
  thickness_mm?: number | null;
  width_mm?: number | null;
  height_mm?: number | null;
  outer_diameter_mm?: number | null;
  inner_diameter_mm?: number | null;
  pitch_x_mm?: number | null;
  pitch_y_mm?: number | null;
  strand_count?: number | null;
  duct_profile?: string | null;
  shape_code?: string | null;
  grade?: string;
  yield_strength_mpa?: number | null;
  tensile_strength_mpa?: number | null;
  shear_capacity_kn?: number | null;
}

export interface DetailingCatalogItem {
  catalog_id: string;
  name: string;
  family: string;
  profile: string;
  standards: string[];
  variants: DetailingVariant[];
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
  structural_tier: "internal_structural_detail";
  installation_stage: string;
  included_in_qty: boolean;
}

export const DETAILING_FAMILIES = detailingData.families as DetailingFamilyMeta[];
export const DETAILING_CATALOG_ITEMS = detailingData.items as DetailingCatalogItem[];

export function getDetailingCatalogItem(catalogId: string): DetailingCatalogItem | undefined {
  return DETAILING_CATALOG_ITEMS.find((item) => item.catalog_id === catalogId);
}

export function searchDetailingCatalog(opts: { family?: string; query?: string } = {}): DetailingCatalogItem[] {
  const tokens = (opts.query ?? "").trim().toLowerCase().split(/\s+/).filter(Boolean);
  return DETAILING_CATALOG_ITEMS.filter((item) => {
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

export interface BuildDetailingComponentOptions {
  catalogId: string;
  componentId: string;
  variantId?: string | null;
  positionM?: [number, number, number];
  rotationDeg?: [number, number, number];
  centerlineM?: [number, number, number][] | null;
  hostComponentId?: string | null;
  assemblyId?: string | null;
  barMark?: string | null;
  coverM?: number | null;
  overrideApproved?: boolean;
  count?: number;
  codeProfileId?: string | null;
  shapeStandard?: string | null;
  zoneTag?: string | null;
  lapLengthMm?: number | null;
  developmentLengthMm?: number | null;
  mandrelFactor?: number | null;
  bendRadiusMm?: number | null;
}

export function buildDetailingComponent(opts: BuildDetailingComponentOptions): EditableModelComponent {
  const entry = getDetailingCatalogItem(opts.catalogId);
  if (!entry) throw new Error(`Unknown detailing catalog_id: ${opts.catalogId}`);
  const variant =
    (opts.variantId ? entry.variants.find((v) => v.variant_id === opts.variantId) : undefined) ?? entry.variants[0];

  const effProfile = resolveEffectiveProfile(entry.profile, opts.catalogId, variant.variant_id);
  const geom: UniversalComponentData["geometry"] = {
    profile: effProfile,
    diameter_mm: variant.diameter_mm ?? null,
    length_mm: variant.length_mm ?? null,
    thickness_mm: variant.thickness_mm ?? null,
    width_mm: variant.width_mm ?? null,
    height_mm: variant.height_mm ?? null,
    outer_diameter_mm: variant.outer_diameter_mm ?? null,
    inner_diameter_mm: variant.inner_diameter_mm ?? null,
    pitch_x_mm: variant.pitch_x_mm ?? null,
    pitch_y_mm: variant.pitch_y_mm ?? null,
    strand_count: variant.strand_count ?? null,
    duct_profile: variant.duct_profile ?? null,
    shape_code: variant.shape_code ?? null,
    bar_mark: opts.barMark ?? null,
    cover_m: opts.coverM ?? null,
    centerline_m: opts.centerlineM ?? null,
    override_approved: opts.overrideApproved ?? false,
    code_profile_id: opts.codeProfileId ?? "IN_IS456_2000_IS13920_2016",
    shape_standard: opts.shapeStandard ?? null,
    cover_reference_surface: "outer_link_surface",
    zone_tag: opts.zoneTag ?? null,
    lap_length_mm: opts.lapLengthMm ?? null,
    development_length_mm: opts.developmentLengthMm ?? null,
    mandrel_factor: opts.mandrelFactor ?? null,
    bend_radius_mm: opts.bendRadiusMm ?? null,
    dimension_source: "standard_catalog",
    modified_from_variant: null,
    custom_note: null,
  };

  const count = opts.count ?? 1;
  const { length_m, area_m2, volume_m3, mass_kg } = computeHardwareVolumeAndMass(
    geom,
    entry.material.density_kg_m3,
    count,
  );
  const dM = Math.max(0.02, (geom.outer_diameter_mm ?? geom.diameter_mm ?? 20) / 1000);
  const lM = Math.max(0.04, (geom.length_mm ?? 1000) / 1000);
  const bbox: [number, number, number] =
    entry.profile === "wwf_mesh"
      ? [Math.max(0.1, (geom.width_mm ?? 2400) / 1000), Math.max(0.1, (geom.height_mm ?? 4800) / 1000), 0.02]
      : [dM, dM, lM];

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
      grade: variant.grade ?? "Fe500D",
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
        { id: "origin", label: "Component Origin", role: "attachment", local_m: [0, 0, 0], normal_local: [0, 0, 1], interface_type: entry.profile },
      ],
    },
    connections: {
      attachment_points: ["origin"],
      host_component_id: opts.hostComponentId ?? null,
      compatible_interfaces: [...entry.compatible_interfaces],
      constraints: [],
    },
    engineering: {
      yield_strength_mpa: variant.yield_strength_mpa ?? null,
      tensile_strength_mpa: variant.tensile_strength_mpa ?? null,
      shear_capacity_kn: variant.shear_capacity_kn ?? null,
      standards: [...entry.standards],
      source_type: "standard_catalog",
      evidence: `Standard detailing spec (${entry.standards.join(", ")})`,
      engineering_status: opts.overrideApproved ? "override_approved" : "catalog_standard_unverified_project",
      override_approved: opts.overrideApproved ?? false,
    },
    quantities: {
      count,
      length_m,
      area_m2,
      volume_m3,
      mass_kg,
      unit: "nos",
      included: entry.included_in_qty,
    },
    bim: {
      ifc_entity: entry.ifc_entity,
      ifc_predefined_type: entry.ifc_predefined_type,
      properties: {
        Standard: entry.standards.join(", "),
        Variant: variant.variant_id,
        Grade: variant.grade ?? "Fe500D",
      },
      requested_lod: 400,
      achieved_lod: 400,
      uniformat_code: entry.uniformat_code,
      uniclass_code: entry.uniclass_code,
    },
    visualization: {
      appearance: { ...entry.appearance },
      simplified_proxy: { kind: "box", size_m: bbox },
      xray_layer: { structural_tier: "internal_structural_detail", layer_group: "Internal Structural Detail" },
      detail_zoom_threshold_m: 25,
    },
    construction: {
      installation_stage: entry.installation_stage,
      assembly_id: opts.assemblyId ?? null,
      assembly_role: entry.profile,
      parent_id: opts.hostComponentId ?? null,
    },
  };

  return {
    id: opts.componentId,
    parent_id: opts.hostComponentId ?? null,
    name: `${entry.name} (${variant.variant_id})`,
    category: entry.layer,
    structural_tier: "internal_structural_detail",
    layer_group: "Internal Structural Detail",
    material_family: entry.material.family,
    visible: true,
    locked: false,
    geometry: { kind: "box", size: bbox },
    transform: { position: pos, rotation_deg: rot, scale: [1, 1, 1] },
    material: {
      name: `${universal.material.grade} (${universal.material.finish})`,
      color: entry.appearance.color,
      roughness: entry.appearance.roughness,
      metalness: entry.appearance.metalness,
    },
    quantity: { included: entry.included_in_qty },
    metadata: {
      source: "universal_detailing_catalog",
      catalog_id: opts.catalogId,
      variant_id: variant.variant_id,
      hardware_profile: entry.profile,
      bar_dia_mm: geom.diameter_mm ?? null,
      override_approved: opts.overrideApproved ?? false,
    },
    universal,
  };
}

export interface ClientBbsRow {
  barMark: string;
  group: string;
  diaMm: number;
  shapeCode: string;
  steelGrade: string;
  count: number;
  lengthM: number;
  cutLengthPerBarM: number;
  weightKg: number;
  componentIds: string[];
  zoneTags: string[];
  mandrelDiaMm: number;
  scheduleDimsMm: Record<string, number>;
  hookAngleDeg?: number | null;
  lapLengthMm?: number | null;
  developmentLengthMm?: number | null;
}

export interface HybridRebarMemberSummary {
  componentId: string;
  memberId: string;
  memberType: string;
  codeProfileId: string;
  barCount: number;
  weightKg: number;
  coverMm: number;
  missingDesignInputs: string[];
}

export function clientAuditBbsAndClearance(components: EditableModelComponent[]) {
  const rebarRows = new Map<string, ClientBbsRow>();
  let totalRebarKg = 0;
  let totalBars = 0;
  let ptCount = 0;
  let ptWeightKg = 0;
  let couplerCount = 0;
  const conflicts: string[] = [];
  const hybridMembers: HybridRebarMemberSummary[] = [];

  const hostsWithExplodedBars = new Set<string>();
  for (const c of components) {
    const u = c.universal;
    const hostId = u?.connections?.host_component_id || c.parent_id;
    const prof = (u?.geometry?.profile || "").toLowerCase();
    if (hostId && ["rebar_bar", "l_bar", "u_bar", "cranked_bar", "stirrup", "spiral", "dowel", "wwf_mesh"].includes(prof)) {
      hostsWithExplodedBars.add(String(hostId));
    }
    const explFrom = (c.metadata as Record<string, unknown> | undefined)?.exploded_from_member_id;
    if (explFrom) hostsWithExplodedBars.add(String(explFrom));
  }

  for (const c of components) {
    const u = c.universal;
    const meta = (c.metadata as Record<string, unknown> | undefined) ?? {};
    const rmodel = meta.reinforcement_model as Record<string, unknown> | undefined;

    if (u?.geometry) {
      const prof = (u.geometry.profile || "").toLowerCase();
      if (u.engineering?.engineering_status === "host_edit_conflict" && u.engineering.conflict_reason) {
        conflicts.push(u.engineering.conflict_reason);
      }
      if (prof === "pt_tendon") {
        ptCount += u.quantities.count;
        ptWeightKg += u.quantities.mass_kg;
        continue;
      }
      if (prof === "coupler") {
        couplerCount += u.quantities.count;
        continue;
      }
      if (["rebar_bar", "l_bar", "u_bar", "cranked_bar", "stirrup", "spiral", "dowel", "wwf_mesh"].includes(prof)) {
        const mark = u.geometry.bar_mark || "B-GEN";
        const dia = Math.round(u.geometry.diameter_mm ?? 16);
        const shape = u.geometry.shape_code || "00";
        const cutPerBar = Number((u.quantities.length_m || 0).toFixed(3));
        const key = `${mark}|${dia}|${shape}|${u.material.grade || "Fe500D"}|${cutPerBar}`;
        const existing: ClientBbsRow = rebarRows.get(key) ?? {
          barMark: mark,
          group: (u.construction.assembly_role ?? prof).replaceAll("_", " "),
          diaMm: dia,
          shapeCode: shape,
          steelGrade: u.material.grade || "Fe500D",
          count: 0,
          lengthM: 0,
          cutLengthPerBarM: cutPerBar,
          weightKg: 0,
          componentIds: [],
          zoneTags: [],
          mandrelDiaMm: Number(u.geometry.mandrel_factor ? u.geometry.mandrel_factor * dia : (dia <= 20 ? 4 * dia : 6 * dia)),
          scheduleDimsMm: (u.geometry.schedule_dimensions_mm as Record<string, number>) ?? { A: Math.round(cutPerBar * 1000) },
          hookAngleDeg: u.geometry.hook_angle_deg ?? null,
          lapLengthMm: u.geometry.lap_length_mm ?? null,
          developmentLengthMm: u.geometry.development_length_mm ?? null,
        };
        existing.count += u.quantities.count;
        existing.lengthM += u.quantities.length_m * u.quantities.count;
        existing.weightKg += u.quantities.mass_kg;
        existing.componentIds.push(c.id);
        const zTag = u.geometry.zone_tag || "general";
        if (!existing.zoneTags.includes(zTag)) existing.zoneTags.push(zTag);
        rebarRows.set(key, existing);
        totalRebarKg += u.quantities.mass_kg;
        totalBars += u.quantities.count;
        continue;
      }
    }

    if (rmodel && Array.isArray(rmodel.bars) && rmodel.bars.length > 0 && !hostsWithExplodedBars.has(c.id)) {
      const mId = String(rmodel.member_id ?? c.id);
      const mType = String(rmodel.member_type ?? "member");
      const cpId = String(rmodel.code_profile_id ?? "IN_IS456_2000_IS13920_2016");
      const covSpec = (rmodel.cover_by_face as Record<string, unknown> | undefined) ?? {};
      const intent = (rmodel.design_intent as Record<string, unknown> | undefined) ?? {};
      let memWt = 0;
      let memCnt = 0;

      for (const rawBar of rmodel.bars as Array<Record<string, unknown>>) {
        const mark = String(rawBar.bar_mark ?? "B-01");
        const dia = Math.round(Number(rawBar.diameter_mm ?? 16));
        const shape = String(rawBar.shape_code ?? "00");
        const grade = String(rawBar.steel_grade ?? "Fe500D");
        const cutM = Number((Number(rawBar.cutting_length_mm ?? 1000) / 1000).toFixed(3));
        const cnt = Number(rawBar.count ?? 1);
        const wt = Number(rawBar.weight_kg ?? 0) * cnt;
        const key = `${mark}|${dia}|${shape}|${grade}|${cutM}`;
        const existing: ClientBbsRow = rebarRows.get(key) ?? {
          barMark: mark,
          group: String(rawBar.bar_role ?? "rebar").replaceAll("_", " "),
          diaMm: dia,
          shapeCode: shape,
          steelGrade: grade,
          count: 0,
          lengthM: 0,
          cutLengthPerBarM: cutM,
          weightKg: 0,
          componentIds: [],
          zoneTags: [],
          mandrelDiaMm: dia <= 20 ? 4 * dia : 6 * dia,
          scheduleDimsMm: (rawBar.schedule_dimensions_mm as Record<string, number>) ?? { A: Math.round(cutM * 1000) },
          hookAngleDeg: rawBar.hook_angle_deg != null ? Number(rawBar.hook_angle_deg) : null,
          lapLengthMm: rawBar.lap_length_mm != null ? Number(rawBar.lap_length_mm) : null,
          developmentLengthMm: rawBar.development_length_mm != null ? Number(rawBar.development_length_mm) : null,
        };
        existing.count += cnt;
        existing.lengthM += cutM * cnt;
        existing.weightKg += wt;
        if (!existing.componentIds.includes(c.id)) existing.componentIds.push(c.id);
        const zTag = String(rawBar.zone_tag ?? "general");
        if (!existing.zoneTags.includes(zTag)) existing.zoneTags.push(zTag);
        rebarRows.set(key, existing);
        totalRebarKg += wt;
        totalBars += cnt;
        memWt += wt;
        memCnt += cnt;
      }

      hybridMembers.push({
        componentId: c.id,
        memberId: mId,
        memberType: mType,
        codeProfileId: cpId,
        barCount: memCnt,
        weightKg: Number(memWt.toFixed(2)),
        coverMm: Number(covSpec.left_mm ?? covSpec.top_mm ?? 40),
        missingDesignInputs: Array.isArray(intent.missing_design_inputs) ? intent.missing_design_inputs.map(String) : [],
      });
    }
  }

  return {
    rows: Array.from(rebarRows.values()).sort((a, b) => b.weightKg - a.weightKg),
    totalRebarKg: Number(totalRebarKg.toFixed(2)),
    totalBars,
    ptCount,
    ptWeightKg: Number(ptWeightKg.toFixed(2)),
    couplerCount,
    conflicts,
    hybridMembers,
  };
}
