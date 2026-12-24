import type {
  EditableGeometry,
  EditableModelComponent,
  EditableModelDocument,
  GeometrySpec,
  ModelImpact,
  OccurrenceOverride,
  OccurrencePattern,
  OccurrenceTypeDefinition,
  Project,
} from "@/lib/types";

const COLORS: Record<string, string> = {
  deck: "#B8C0CC",
  slabs: "#C4CBD6",
  road: "#263241",
  asphalt: "#263241",
  barriers: "#E2E8F0",
  piers: "#60A5FA",
  pier_caps: "#9CB4CE",
  columns: "#9BB3CC",
  beams: "#8EACC7",
  shear_core: "#788596",
  girders: "#5A738C",
  trusses: "#4B6982",
  cables: "#64748B",
  bracing: "#4D6C86",
  bearings: "#334155",
  rebar_cages: "#C2593F",
  pt_ducts: "#EAB308",
  gusset_plates: "#64748B",
  foundations: "#94A3B8",
  piles: "#7C8694",
  pile_caps: "#8D96A4",
  footings: "#8D96A4",
  raft: "#8892A0",
  plinth_beams: "#98A2B0",
  abutments: "#A5AEB9",
  wingwalls: "#9FA9B5",
  blinding: "#A3A8AE",
  excavation: "#F59E0B",
  grading: "#A68966",
  pipe: "#22D3EE",
  drainage: "#38BDF8",
  glazing: "#78BDCF",
  cladding: "#CBD5E1",
  roofing: "#94A3B8",
};

export type UnifiedSceneLayerKey =
  | "terrain"
  | "roads"
  | "buildings"
  | "flyover"
  | "bridge"
  | "pipeline"
  | "drainage"
  | "excavation"
  | "construction"
  | "water"
  | "trees"
  | "labels";

const UNIFIED_LAYER_PATTERNS: Partial<Record<UnifiedSceneLayerKey, RegExp>> = {
  roads: /(road|asphalt|shoulder|marking|pavement)/i,
  buildings: /(building|column|beam|slab|wall|roof|glazing|cladding|door|window|stair|footing|foundation|gusset|bolt|fastener|plate|truss|bracing|rafter|purlin)/i,
  flyover: /(flyover|viaduct|ramp)/i,
  bridge: /(bridge|pier|abutment|girder|deck|bearing|cable|diaphragm)/i,
  pipeline: /(pipeline|pipe|mep|duct|valve|cable_tray|utility)/i,
  drainage: /(drain|storm|culvert|gutter|downpipe)/i,
  excavation: /(excav|trench|grading|backfill|earthwork)/i,
  construction: /(temp|formwork|shore|scaffold|crane|construction)/i,
};

export function componentMatchesScene3dLayer(
  component: Pick<EditableModelComponent, "category" | "layer_group" | "material_family" | "structural_tier">,
  layerKey: UnifiedSceneLayerKey,
): boolean {
  const rx = UNIFIED_LAYER_PATTERNS[layerKey];
  if (!rx) return false;
  const hay = `${component.category ?? ""} ${component.layer_group ?? ""} ${component.material_family ?? ""} ${component.structural_tier ?? ""}`;
  return rx.test(hay);
}

export function isComponentVisibleInUnifiedLayers(
  component: Pick<EditableModelComponent, "id" | "category" | "layer_group" | "material_family" | "structural_tier">,
  scene3dLayers: Partial<Record<UnifiedSceneLayerKey, boolean>>,
): boolean {
  for (const [key, rx] of Object.entries(UNIFIED_LAYER_PATTERNS) as Array<[UnifiedSceneLayerKey, RegExp]>) {
    if (scene3dLayers[key] === false) {
      const hay = `${component.category ?? ""} ${component.layer_group ?? ""} ${component.material_family ?? ""} ${component.structural_tier ?? ""}`;
      if (rx.test(hay)) return false;
    }
  }
  return true;
}

const vec3 = (value: unknown, fallback: [number, number, number]): [number, number, number] =>
  Array.isArray(value) && value.length === 3
    ? [Number(value[0]) || 0, Number(value[1]) || 0, Number(value[2]) || 0]
    : [...fallback];

export function occurrenceIdFor(patternId: string, index: number): string {
  return `occ::${patternId}::${index}`;
}

export function parseOccurrenceId(occurrenceId: string): { patternId: string; index: number } | null {
  if (typeof occurrenceId !== "string" || !occurrenceId.startsWith("occ::")) return null;
  const rest = occurrenceId.slice(5);
  const sep = rest.lastIndexOf("::");
  if (sep <= 0) return null;
  const patternId = rest.slice(0, sep);
  const idxStr = rest.slice(sep + 2);
  if (!/^\d+$/.test(idxStr)) return null;
  return { patternId, index: Number(idxStr) };
}

function rotateSxyz(
  point: [number, number, number],
  rotationDeg: [number, number, number],
): [number, number, number] {
  const [x, y, z] = point;
  const rx = (rotationDeg[0] * Math.PI) / 180;
  const ry = (rotationDeg[1] * Math.PI) / 180;
  const rz = (rotationDeg[2] * Math.PI) / 180;
  const cx = Math.cos(rx), sx = Math.sin(rx);
  const cy = Math.cos(ry), sy = Math.sin(ry);
  const cz = Math.cos(rz), sz = Math.sin(rz);
  const y1 = y * cx - z * sx;
  const z1 = y * sx + z * cx;
  const x2 = x * cy + z1 * sy;
  const z2 = -x * sy + z1 * cy;
  const x3 = x2 * cz - y1 * sz;
  const y3 = x2 * sz + y1 * cz;
  return [x3, y3, z2];
}

function patternOccurrenceTransform(
  pattern: OccurrencePattern,
  index: number,
  basePos: [number, number, number],
  baseRot: [number, number, number],
  baseScale: [number, number, number],
): {
  position: [number, number, number];
  rotation_deg: [number, number, number];
  scale: [number, number, number];
} {
  const tflat = pattern.transforms_flat;
  if (Array.isArray(tflat) && tflat.length >= 9 * (index + 1)) {
    const off = 9 * index;
    return {
      position: [Number(tflat[off]), Number(tflat[off + 1]), Number(tflat[off + 2])],
      rotation_deg: [Number(tflat[off + 3]), Number(tflat[off + 4]), Number(tflat[off + 5])],
      scale: [Number(tflat[off + 6]), Number(tflat[off + 7]), Number(tflat[off + 8])],
    };
  }
  const kind = pattern.kind || "grid";
  const grid = pattern.grid ?? {};
  if (kind === "grid") {
    const cols = Math.max(1, Math.trunc(Number(grid.cols ?? 1)));
    const rows = Math.max(1, Math.trunc(Number(grid.rows ?? 1)));
    const px = Number(grid.pitch_x_m ?? 0);
    const py = Number(grid.pitch_y_m ?? 0);
    const r = Math.floor(index / cols);
    const c = index % cols;
    const centered = Boolean(grid.centered);
    const lx = centered ? (c - (cols - 1) * 0.5) * px : c * px;
    const ly = centered ? (r - (rows - 1) * 0.5) * py : r * py;
    const lz = Number(grid.offset_z_m ?? 0);
    const scaled: [number, number, number] = [lx * baseScale[0], ly * baseScale[1], lz * baseScale[2]];
    const rvec = baseRot[0] || baseRot[1] || baseRot[2] ? rotateSxyz(scaled, baseRot) : scaled;
    return {
      position: [basePos[0] + rvec[0], basePos[1] + rvec[1], basePos[2] + rvec[2]],
      rotation_deg: [...baseRot],
      scale: [...baseScale],
    };
  }
  if (kind === "linear") {
    const step = grid.step_m;
    const sx = Array.isArray(step) && step.length === 3 ? Number(step[0]) : Number(grid.pitch_x_m ?? grid.pitch_m ?? 0);
    const sy = Array.isArray(step) && step.length === 3 ? Number(step[1]) : Number(grid.pitch_y_m ?? 0);
    const sz = Array.isArray(step) && step.length === 3 ? Number(step[2]) : Number(grid.pitch_z_m ?? 0);
    const scaled: [number, number, number] = [
      index * sx * baseScale[0],
      index * sy * baseScale[1],
      index * sz * baseScale[2],
    ];
    const rvec = baseRot[0] || baseRot[1] || baseRot[2] ? rotateSxyz(scaled, baseRot) : scaled;
    return {
      position: [basePos[0] + rvec[0], basePos[1] + rvec[1], basePos[2] + rvec[2]],
      rotation_deg: [...baseRot],
      scale: [...baseScale],
    };
  }
  return {
    position: [...basePos],
    rotation_deg: [...baseRot],
    scale: [...baseScale],
  };
}

function resolvePatternDefaults(
  pat: OccurrencePattern,
  typeDefs: Record<string, OccurrenceTypeDefinition>,
) {
  const patternId = String(pat.pattern_id);
  const typeId = String(pat.type_id ?? "");
  const tdef = typeDefs[typeId];
  const category = String(pat.category ?? tdef?.category ?? "bolts_fasteners");
  return {
    patternId,
    typeId,
    tdef,
    basePos: vec3(pat.base_transform?.position, [0, 0, 0]),
    baseRot: vec3(pat.base_transform?.rotation_deg, [0, 0, 0]),
    baseScale: vec3(pat.base_transform?.scale, [1, 1, 1]),
    zoneId: String(pat.zone_id ?? "default"),
    assemblyId: pat.assembly_id ?? undefined,
    hostComponentId: pat.host_component_id ?? undefined,
    category,
    structuralTier: pat.structural_tier ?? tdef?.structural_tier ?? "secondary_connections",
    layerGroup: pat.layer_group ?? tdef?.layer_group ?? category,
    baseMat: {
      name: tdef?.material?.name ?? "steel",
      color: tdef?.material?.color ?? "#475569",
      roughness: tdef?.material?.roughness ?? 0.45,
      metalness: tdef?.material?.metalness ?? 0.65,
    },
    materialFamily: String(tdef?.material?.family ?? tdef?.material_family ?? "steel"),
    baseGeom: (tdef?.geometry ?? { kind: "box", size: [0.05, 0.05, 0.05] }) as EditableGeometry,
    baseUnitQty: tdef?.unit_quantities ?? {},
    catalogId: String(pat.catalog_id ?? tdef?.catalog_id ?? ""),
    baseVariant: String(pat.variant_id ?? tdef?.variant_id ?? ""),
    baseName: String(tdef?.name ?? (typeId || category)),
    patVisible: pat.visible ?? true,
    patLocked: pat.locked ?? false,
    patQtyInc: pat.quantity_included ?? true,
  };
}

function buildSingleOccurrence(
  pat: OccurrencePattern,
  defaults: ReturnType<typeof resolvePatternDefaults>,
  idx: number,
  overrides: Record<string, OccurrenceOverride>,
): EditableModelComponent {
  const {
    patternId,
    typeId,
    tdef,
    basePos,
    baseRot,
    baseScale,
    zoneId,
    assemblyId,
    hostComponentId,
    category,
    structuralTier,
    layerGroup,
    baseMat,
    materialFamily,
    baseGeom,
    baseUnitQty,
    catalogId,
    baseVariant,
    baseName,
    patVisible,
    patLocked,
    patQtyInc,
  } = defaults;
  const occId = occurrenceIdFor(patternId, idx);
  const ov = overrides[occId];

  let { position, rotation_deg, scale } = patternOccurrenceTransform(
    pat,
    idx,
    basePos,
    baseRot,
    baseScale,
  );
  if (ov?.transform) {
    if (ov.transform.position) position = vec3(ov.transform.position, position);
    if (ov.transform.rotation_deg) rotation_deg = vec3(ov.transform.rotation_deg, rotation_deg);
    if (ov.transform.scale) scale = vec3(ov.transform.scale, scale);
  }

  const geometry = (ov?.geometry ? { ...ov.geometry } : { ...baseGeom }) as EditableGeometry;
  const material = {
    ...baseMat,
    ...(ov?.material ?? {}),
  };
  const variantId = String(ov?.variant_id ?? baseVariant);
  const uqty = ov?.unit_quantities ? { ...ov.unit_quantities } : { ...baseUnitQty };

  const metadata: Record<string, unknown> = {
    ...(tdef?.metadata ?? {}),
    ...(pat.metadata ?? {}),
    occurrence_id: occId,
    pattern_id: patternId,
    type_id: typeId,
    zone_id: zoneId,
    ...(assemblyId ? { assembly_id: assemblyId } : {}),
    ...(hostComponentId ? { host_component_id: hostComponentId } : {}),
    ...(catalogId ? { catalog_id: catalogId } : {}),
    ...(variantId ? { variant_id: variantId } : {}),
    ...(ov?.custom_note !== undefined ? { custom_note: ov.custom_note } : {}),
    ...(ov?.metadata ?? {}),
  };

  const comp: EditableModelComponent = {
    id: occId,
    parent_id: null,
    name: String(ov?.name ?? `${baseName} #${idx + 1}`),
    category,
    structural_tier: structuralTier,
    layer_group: layerGroup,
    material_family: materialFamily,
    visible: ov?.visible !== undefined ? Boolean(ov.visible) : Boolean(patVisible),
    locked: ov?.locked !== undefined ? Boolean(ov.locked) : Boolean(patLocked),
    geometry,
    transform: { position, rotation_deg, scale },
    material,
    quantity: {
      included: ov?.quantity_included !== undefined ? Boolean(ov.quantity_included) : Boolean(patQtyInc),
      ...uqty,
    },
    metadata,
    occurrence_id: occId,
    pattern_id: patternId,
    type_id: typeId,
    zone_id: zoneId,
    ...(catalogId ? { catalog_id: catalogId } : {}),
    ...(assemblyId ? { assembly_id: assemblyId } : {}),
    ...(hostComponentId ? { host_component_id: hostComponentId } : {}),
  };

  if (tdef?.universal) {
    const uCopy = JSON.parse(JSON.stringify(tdef.universal)) as NonNullable<EditableModelComponent["universal"]>;
    if (!uCopy.identity) (uCopy as unknown as Record<string, unknown>).identity = {};
    const uId = uCopy.identity as unknown as Record<string, unknown>;
    uId.component_id = occId;
    uId.occurrence_id = occId;
    uId.type_id = typeId;
    uId.zone_id = zoneId;
    if (variantId) uId.variant = variantId;
    if (catalogId && !uId.catalog_id) uId.catalog_id = catalogId;
    if (!uCopy.placement) (uCopy as unknown as Record<string, unknown>).placement = {};
    uCopy.placement.position_m = [...position];
    uCopy.placement.rotation_deg = [...rotation_deg];
    if (ov?.universal) {
      const ovU = ov.universal as Record<string, unknown>;
      for (const [uk, uv] of Object.entries(ovU)) {
        if (uv && typeof uv === "object" && !Array.isArray(uv)) {
          const cur = (uCopy as unknown as Record<string, unknown>)[uk];
          (uCopy as unknown as Record<string, unknown>)[uk] =
            cur && typeof cur === "object" ? { ...(cur as Record<string, unknown>), ...(uv as Record<string, unknown>) } : uv;
        } else {
          (uCopy as unknown as Record<string, unknown>)[uk] = uv;
        }
      }
    }
    comp.universal = uCopy;
  }

  return comp;
}

/**
 * Expand occurrence_patterns[] + type_definitions{} + sparse overrides{} into full component dicts,
 * matching backend `expand_occurrence_patterns(doc)` 1:1 (0 omitted, 0 duplicated).
 * Purely deterministic and read-only on `document`: never mutates `visible` flags.
 */
export function expandOccurrencePatterns(
  document: EditableModelDocument | null | undefined,
): EditableModelComponent[] {
  if (!document) return [];
  const baseComponents = Array.isArray(document.components) ? document.components : [];
  const patterns = Array.isArray(document.occurrence_patterns) ? document.occurrence_patterns : [];
  if (!patterns.length) return [...baseComponents];

  const typeDefs: Record<string, OccurrenceTypeDefinition> = document.type_definitions ?? {};
  const overrides: Record<string, OccurrenceOverride> = document.overrides ?? {};
  const expanded: EditableModelComponent[] = [...baseComponents];

  for (const pat of patterns) {
    if (!pat || !pat.pattern_id || !Number.isFinite(pat.count) || pat.count <= 0) continue;
    const defaults = resolvePatternDefaults(pat, typeDefs);
    for (let idx = 0; idx < pat.count; idx += 1) {
      expanded.push(buildSingleOccurrence(pat, defaults, idx, overrides));
    }
  }

  return expanded;
}

/**
 * O(1) lookup for a single base component or pattern occurrence without
 * expanding all 56k+ occurrences on selection or click.
 */
export function findExpandedComponentById(
  document: EditableModelDocument | null | undefined,
  id: string | null | undefined,
): EditableModelComponent | null {
  if (!document || !id) return null;
  const baseComponents = Array.isArray(document.components) ? document.components : [];
  const direct = baseComponents.find((c) => c.id === id);
  if (direct) return direct;

  const parsed = parseOccurrenceId(id);
  if (!parsed) return null;
  const patterns = Array.isArray(document.occurrence_patterns) ? document.occurrence_patterns : [];
  const pat = patterns.find(
    (p) => p && String(p.pattern_id) === parsed.patternId && Number.isFinite(p.count) && parsed.index >= 0 && parsed.index < p.count,
  );
  if (!pat) return null;
  const defaults = resolvePatternDefaults(pat, document.type_definitions ?? {});
  return buildSingleOccurrence(pat, defaults, parsed.index, document.overrides ?? {});
}

export function documentFromGeometrySpec(
  project: Project,
  scenarioId: number,
  spec: GeometrySpec,
): EditableModelDocument {
  const seen = new Set<string>();
  const components: EditableModelComponent[] = (spec.objects ?? []).map((object, index) => {
    const raw = `${object.layer}-${object.name}`.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
    let id = raw || `component-${index + 1}`;
    let suffix = 2;
    while (seen.has(id)) id = `${raw}-${suffix++}`;
    seen.add(id);
    const isBox = object.kind === "box";
    return {
      id,
      parent_id: null,
      name: object.name,
      category: object.layer,
      visible: true,
      locked: false,
      geometry: isBox
        ? { kind: "box", size: vec3(object.size, [1, 1, 1]) }
        : {
            kind: "cylinder",
            start: vec3(object.start, [0, 0, 0]),
            end: vec3(object.end, [0, 0, 1]),
            radius_m: Number(object.radius_m ?? 0.5),
          },
      transform: {
        position: isBox ? vec3(object.center, [0, 0, 0]) : [0, 0, 0],
        rotation_deg: vec3(object.rotation_deg,[0, 0, Number(object.rotation_z_deg ?? 0)]),
        scale: [1, 1, 1],
      },
      material: {
        name: "Generated material",
        color: COLORS[object.layer.toLowerCase()] ?? "#94A3B8",
        roughness: 0.75,
        metalness: 0,
      },
      quantity: { included: true },
    };
  });
  return {
    schema_version: 1,
    project_id: project.id,
    scenario_id: scenarioId,
    project_type: project.project_type,
    units: "metric",
    origin: {
      lng: project.center_lng ?? 77.5946,
      lat: project.center_lat ?? 12.9716,
      elevation_m: 0,
      heading_deg: 0,
    },
    generator_parameters: {},
    components,
    metadata: { source: "generated_fallback", frame: "local_enu_meters" },
    structural_layout: { rule_preset: { min_member_spacing_m: 1, max_slope_percent: 12, min_clearance_m: 3, max_dimension_m: 500 }, assumptions: ["Conceptual layout generated from available project data."] },
  };
}

function polygonAreaXY(points: Array<[number, number]>): number {
  if (!Array.isArray(points) || points.length < 3) return 0;
  let area = 0;
  for (let i = 0; i < points.length; i += 1) {
    const [x1, y1] = points[i];
    const [x2, y2] = points[(i + 1) % points.length];
    area += Number(x1) * Number(y2) - Number(x2) * Number(y1);
  }
  return Math.abs(area) * 0.5;
}

export function estimateDocument(document: EditableModelDocument | null): ModelImpact | null {
  if (!document) return null;
  const allComponents = expandOccurrencePatterns(document);
  // Visual-only concepts exclude every member from quantities. Zero would
  // imply a measured absence of material or cost, rather than unavailable data.
  if (
    allComponents.length &&
    allComponents.every(
      (component) =>
        component.quantity?.included === false ||
        component.universal?.quantities?.included === false,
    )
  ) {
    return null;
  }
  let concrete = 0;
  let concreteUnmodeledRebar = 0;
  let asphalt = 0;
  let excavation = 0;
  let backfill = 0;
  let steel = 0;
  let rebarModeledKg = 0;
  let timberM3 = 0;
  let pipeLengthM = 0;
  const unknownQuantityComponentIds: string[] = [];
  const concreteWithModeledRebar = new Set<string>();
  const readFiniteNumber = (val: unknown): number | null => {
    if (val === null || val === undefined || val === "") return null;
    const n = Number(val);
    return Number.isFinite(n) ? n : null;
  };
  for (const component of allComponents) {
    const matFam = (component.universal?.material?.family || component.material_family || "").toLowerCase();
    const hostCid = component.universal?.connections?.host_component_id ?? component.host_component_id;
    if (matFam === "rebar" && hostCid) {
      concreteWithModeledRebar.add(hostCid);
    }
  }
  for (const component of allComponents) {
    if (
      !component.visible ||
      component.quantity?.included === false ||
      component.universal?.quantities?.included === false
    ) {
      continue;
    }
    if (component.universal) {
      const uQty = component.universal.quantities as Record<string, unknown> | undefined | null;
      const uGeom = component.universal.geometry as Record<string, unknown> | undefined | null;
      const matFam = (component.universal.material?.family || component.material_family || "steel").toLowerCase();
      if (!uQty || typeof uQty !== "object") {
        unknownQuantityComponentIds.push(component.id);
        continue;
      }
      if (matFam === "rebar") {
        const mass = readFiniteNumber(uQty.mass_kg);
        if (mass === null) unknownQuantityComponentIds.push(component.id);
        else rebarModeledKg += mass;
      } else if (matFam === "steel") {
        const mass = readFiniteNumber(uQty.mass_kg);
        if (mass === null) unknownQuantityComponentIds.push(component.id);
        else steel += mass;
      } else if (matFam === "timber") {
        const vol = readFiniteNumber(uQty.volume_m3);
        if (vol === null) unknownQuantityComponentIds.push(component.id);
        else timberM3 += vol;
      } else if (matFam === "asphalt") {
        const vol = readFiniteNumber(uQty.volume_m3);
        if (vol === null) unknownQuantityComponentIds.push(component.id);
        else asphalt += vol;
      } else if (matFam === "glazing") {
        concrete += 0; // explicitly exclude facade glazing from RCC concrete
      } else if (matFam === "envelope" || matFam === "masonry") {
        concrete += 0; // exclude brickwork/envelope finishes from RCC concrete
      } else if (matFam === "concrete") {
        const catL = (component.category || "").toLowerCase();
        if (catL === "blinding" || catL === "grout_pad") {
          concrete += 0; // blinding & grout pads are excluded from structural RCC concrete
        } else {
          const volM3 = readFiniteNumber(uQty.volume_m3);
          if (volM3 === null) {
            unknownQuantityComponentIds.push(component.id);
          } else {
            concrete += volM3;
            if (!concreteWithModeledRebar.has(component.id)) {
              concreteUnmodeledRebar += volM3;
            }
          }
        }
      } else if (matFam === "earthwork") {
        const cutV = readFiniteNumber(uGeom?.cut_volume_m3) ?? 0;
        const fillV = readFiniteNumber(uGeom?.fill_volume_m3) ?? 0;
        const volM3 = readFiniteNumber(uQty.volume_m3);
        const catL = (component.category || "").toLowerCase();
        if (cutV > 0) excavation += cutV;
        else if (catL.includes("excav") || catL.includes("trench")) {
          if (volM3 === null) unknownQuantityComponentIds.push(component.id);
          else excavation += volM3;
        }
        if (fillV > 0) backfill += fillV;
        else if (catL.includes("backfill") || catL.includes("embank")) {
          if (volM3 === null) unknownQuantityComponentIds.push(component.id);
          else backfill += volM3;
        }
      }
      const mepProf = String(uGeom?.profile || "").toLowerCase();
      if (["mep_pipe", "mep_duct_round", "mep_duct_rect", "mep_cable_tray"].includes(mepProf)) {
        const lenM = readFiniteNumber(uQty.length_m);
        if (lenM === null) {
          if (!unknownQuantityComponentIds.includes(component.id)) {
            unknownQuantityComponentIds.push(component.id);
          }
        } else {
          pipeLengthM += lenM;
        }
      }
      continue;
    }
    if (component.occurrence_id) {
      const fam = (component.material_family || "").toLowerCase();
      const qMass = readFiniteNumber(component.quantity?.mass_kg);
      const qVol = readFiniteNumber(component.quantity?.volume_m3);
      const qLen = readFiniteNumber(component.quantity?.length_m);
      if (fam === "rebar" && qMass !== null) {
        rebarModeledKg += qMass;
        continue;
      }
      if ((fam === "steel" || (component.category || "").toLowerCase().includes("bolt")) && qMass !== null) {
        steel += qMass;
        continue;
      }
      if (fam === "concrete" && qVol !== null) {
        concrete += qVol;
        if (!concreteWithModeledRebar.has(component.id)) {
          concreteUnmodeledRebar += qVol;
        }
        continue;
      }
      if (qLen !== null && (component.category || "").toLowerCase().includes("pipe")) {
        pipeLengthM += qLen;
        continue;
      }
    }
    const layer = (component.category || "").toLowerCase();
    if (
      layer.includes("rebar") ||
      layer.includes("pt_duct") ||
      layer === "expansion_joints" ||
      layer === "markings" ||
      layer === "glazing" ||
      layer === "cladding" ||
      layer === "roofing" ||
      layer === "lighting" ||
      layer === "drainage"
    ) {
      continue;
    }
    let volume = 0;
    if (!component.geometry || !component.transform?.scale) {
      unknownQuantityComponentIds.push(component.id);
      continue;
    }
    if (component.geometry.kind === "box" || component.geometry.kind === "extrusion") {
      const ext = component.geometry as { footprint_xy?: [number, number][]; height_m?: number; size: [number, number, number] };
      if (component.geometry.kind === "extrusion" && Array.isArray(ext.footprint_xy) && ext.footprint_xy.length >= 3) {
        const area = polygonAreaXY(ext.footprint_xy) * component.transform.scale[0] * component.transform.scale[1];
        const height = Number(ext.height_m ?? ext.size[2] ?? 1) * component.transform.scale[2];
        volume = area * height;
      } else {
        volume = component.geometry.size.reduce((total, value, i) => total * value * component.transform.scale[i], 1);
      }
    } else if (component.geometry.kind === "cylinder" || component.geometry.kind === "sweep") {
      const { start, end, radius_m } = component.geometry;
      const length = Math.hypot(end[0] - start[0], end[1] - start[1], end[2] - start[2]);
      volume = Math.PI * radius_m * radius_m * length * component.transform.scale[0] * component.transform.scale[1];
    }
    if (layer.includes("excav") || layer.includes("trench")) excavation += volume;
    else if (layer.includes("road") || layer.includes("asphalt")) asphalt += volume;
    else if (
      layer.includes("steel") ||
      layer.includes("truss") ||
      layer.includes("arch") ||
      layer.includes("girder") ||
      layer.includes("bracing") ||
      layer.includes("gusset") ||
      layer.includes("bearing") ||
      layer.includes("cable") ||
      layer.includes("diaphragm") ||
      layer.includes("railing")
    ) {
      steel += volume * 7850 * (component.geometry.kind === "box" || component.geometry.kind === "extrusion" ? 0.12 : layer === "cables" ? 0.75 : 0.18);
    } else if (!layer.includes("pipe") && layer !== "blinding" && layer !== "grout_pad" && layer !== "backfill" && layer !== "bedding" && layer !== "grading") {
      const cVol = layer.includes("barrier") ? volume * 0.65 : volume;
      concrete += cVol;
      if (!concreteWithModeledRebar.has(component.id)) {
        concreteUnmodeledRebar += cVol;
      }
    }
  }
  const rebar = rebarModeledKg + concreteUnmodeledRebar * 110;
  const total = concrete * 8500 + asphalt * 11000 + excavation * 250 + (steel + rebar) * 75 + timberM3 * 65000;
  return {
    quantities: {
      concrete_m3: concrete,
      cement_bags: concrete * 7.2,
      steel_kg: steel,
      rebar_kg: rebar,
      excavation_m3: excavation,
      backfill_m3: backfill,
      formwork_sqm: concrete ? concrete ** (2 / 3) * 6 : 0,
      asphalt_m3: asphalt,
      pipe_length_m: Number(pipeLengthM.toFixed(2)),
      pipe_diameter_mm: pipeLengthM > 0 ? 150 : 0,
    },
    total_cost_estimate: total,
    currency: "INR",
    unknown_quantity_component_ids: unknownQuantityComponentIds,
  };
}
