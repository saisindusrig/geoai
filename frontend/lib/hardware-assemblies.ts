import {
  buildHardwareComponent,
  computeSnapPoints,
  getHardwareCatalogItem,
  syncUniversalComponentEdits,
} from "@/lib/hardware-catalog";
import type { EditableModelComponent, EditableModelDocument } from "@/lib/types";
import type { UniversalComponentData } from "@/lib/universal-component";

export interface BoltedPlateAssemblyOptions {
  assemblyId?: string;
  name?: string;
  originM?: [number, number, number];
  rotationDeg?: [number, number, number];
  plateCatalogId?: string;
  plateVariantId?: string;
  boltCatalogId?: string;
  boltVariantId?: string;
  washerCatalogId?: string;
  washerVariantId?: string | null;
  nutCatalogId?: string;
  nutVariantId?: string | null;
  includeTopWasher?: boolean;
  includeBottomWasher?: boolean;
  includeNut?: boolean;
  rows?: number | null;
  cols?: number | null;
  pitchXMm?: number | null;
  pitchYMm?: number | null;
  customPlateDimensions?: Partial<UniversalComponentData["geometry"]> | null;
  customBoltDimensions?: Partial<UniversalComponentData["geometry"]> | null;
  customMaterial?: Partial<UniversalComponentData["material"]> | null;
  customNote?: string | null;
  hostComponentId?: string | null;
  requestedLod?: number;
}

export interface HardwareArrayOptions {
  arrayId?: string;
  catalogId: string;
  variantId?: string | null;
  originM?: [number, number, number];
  rotationDeg?: [number, number, number];
  rows?: number;
  cols?: number;
  spacingXM?: number;
  spacingYM?: number;
  centered?: boolean;
  customDimensions?: Partial<UniversalComponentData["geometry"]> | null;
  customMaterial?: Partial<UniversalComponentData["material"]> | null;
  hostComponentId?: string | null;
  assemblyId?: string | null;
  requestedLod?: number;
}

function rotateXyzDeg(
  point: [number, number, number],
  rotDeg: [number, number, number],
): [number, number, number] {
  const [x, y, z] = point;
  const rx = (rotDeg[0] * Math.PI) / 180;
  const ry = (rotDeg[1] * Math.PI) / 180;
  const rz = (rotDeg[2] * Math.PI) / 180;
  const cx = Math.cos(rx), sx = Math.sin(rx);
  const cy = Math.cos(ry), sy = Math.sin(ry);
  const cz = Math.cos(rz), sz = Math.sin(rz);

  const y1 = y * cx - z * sx;
  const z1 = y * sx + z * cx;
  const x1 = x;

  const x2 = x1 * cy + z1 * sy;
  const z2 = -x1 * sy + z1 * cy;
  const y2 = y1;

  const x3 = x2 * cz - y2 * sz;
  const y3 = x2 * sz + y2 * cz;
  const z3 = z2;

  return [Number(x3.toFixed(6)), Number(y3.toFixed(6)), Number(z3.toFixed(6))];
}

function translateLocal(
  origin: [number, number, number],
  localOffset: [number, number, number],
  rotDeg: [number, number, number],
): [number, number, number] {
  const [rx, ry, rz] = rotateXyzDeg(localOffset, rotDeg);
  return [
    Number((origin[0] + rx).toFixed(6)),
    Number((origin[1] + ry).toFixed(6)),
    Number((origin[2] + rz).toFixed(6)),
  ];
}

function matchDiameterVariant(
  catalogId: string,
  diameterMm: number | null | undefined,
  requested?: string | null,
): string | null {
  if (requested) return requested;
  if (!diameterMm) return null;
  const entry = getHardwareCatalogItem(catalogId);
  if (!entry) return null;
  const targetPrefix = `M${Math.round(diameterMm)}`;
  let bestId: string | null = null;
  let bestDiff = 1e9;
  for (const v of entry.variants) {
    if (v.variant_id === targetPrefix || v.variant_id.startsWith(`${targetPrefix}-`)) {
      return v.variant_id;
    }
    const vd = v.diameter_mm ?? v.inner_diameter_mm;
    if (vd != null) {
      const diff = Math.abs(vd - diameterMm);
      if (diff < bestDiff) {
        bestDiff = diff;
        bestId = v.variant_id;
      }
    }
  }
  return bestId;
}

export function generateBoltedPlateAssembly(opts: BoltedPlateAssemblyOptions = {}): {
  assemblyId: string;
  spec: Required<Pick<BoltedPlateAssemblyOptions, "assemblyId" | "plateVariantId" | "boltVariantId" | "includeTopWasher" | "includeBottomWasher" | "includeNut">> & BoltedPlateAssemblyOptions;
  components: EditableModelComponent[];
  summary: {
    totalComponents: number;
    counts: { plate: number; bolt: number; washer: number; nut: number };
    totalMassKg: number;
    boltGrid: string;
    washerVariant: string | null;
    nutVariant: string | null;
  };
} {
  const assemblyId = opts.assemblyId ?? "asm-bolted-plate-01";
  const name = opts.name ?? "Bolted Connection Plate Assembly";
  const originM = opts.originM ?? [0, 0, 0];
  const rotationDeg = opts.rotationDeg ?? [0, 0, 0];
  const plateCatalogId = opts.plateCatalogId ?? "hw.plate.structural";
  const plateVariantId = opts.plateVariantId ?? "300x300x16-2x2";
  const boltCatalogId = opts.boltCatalogId ?? "hw.bolt.hsfg_hex";
  const boltVariantId = opts.boltVariantId ?? "M20x70-10.9";
  const washerCatalogId = opts.washerCatalogId ?? "hw.washer.structural_flat";
  const nutCatalogId = opts.nutCatalogId ?? "hw.nut.hex_std";
  const includeTopWasher = opts.includeTopWasher ?? true;
  const includeBottomWasher = opts.includeBottomWasher ?? true;
  const includeNut = opts.includeNut ?? true;

  const customPlate: Partial<UniversalComponentData["geometry"]> = {
    ...(opts.customPlateDimensions ?? {}),
  };
  if (opts.rows != null) customPlate.hole_rows = opts.rows;
  if (opts.cols != null) customPlate.hole_cols = opts.cols;
  if (opts.pitchXMm != null) customPlate.pitch_x_mm = opts.pitchXMm;
  if (opts.pitchYMm != null) customPlate.pitch_y_mm = opts.pitchYMm;

  const normalizedSpec = {
    ...opts,
    assemblyId,
    name,
    originM,
    rotationDeg,
    plateCatalogId,
    plateVariantId,
    boltCatalogId,
    boltVariantId,
    washerCatalogId,
    nutCatalogId,
    includeTopWasher,
    includeBottomWasher,
    includeNut,
  };

  const plateId = `${assemblyId}:plate`;
  const plateComp = buildHardwareComponent({
    catalogId: plateCatalogId,
    componentId: plateId,
    variantId: plateVariantId,
    positionM: originM,
    rotationDeg,
    customDimensions: Object.keys(customPlate).length > 0 ? customPlate : null,
    customMaterial: opts.customMaterial,
    customNote: opts.customNote,
    hostComponentId: opts.hostComponentId,
    assemblyId,
    assemblyRole: "plate",
    nameOverride: `${name} Plate (${plateVariantId})`,
    requestedLod: opts.requestedLod ?? 400,
  });
  plateComp.metadata = { ...(plateComp.metadata ?? {}), assembly_spec: normalizedSpec };

  const pGeom = plateComp.universal!.geometry;
  const plateTM = (pGeom.thickness_mm ?? 16) / 1000;
  const plateWMm = pGeom.width_mm ?? 300;
  const plateHMm = pGeom.height_mm ?? 300;
  const rows = Math.max(1, Math.round(pGeom.hole_rows ?? opts.rows ?? 2));
  const cols = Math.max(1, Math.round(pGeom.hole_cols ?? opts.cols ?? 2));
  const pxM = (pGeom.pitch_x_mm ?? plateWMm * 0.6) / 1000;
  const pyM = (pGeom.pitch_y_mm ?? plateHMm * 0.6) / 1000;

  const boltProbe = buildHardwareComponent({
    catalogId: boltCatalogId,
    componentId: `${assemblyId}:bolt-probe`,
    variantId: boltVariantId,
    customDimensions: opts.customBoltDimensions,
    customMaterial: opts.customMaterial,
  });
  const boltDiaMm = boltProbe.universal!.geometry.diameter_mm ?? 20;
  const boltLenM = (boltProbe.universal!.geometry.length_mm ?? 70) / 1000;

  const washerVariant = matchDiameterVariant(washerCatalogId, boltDiaMm, opts.washerVariantId);
  const nutVariant = matchDiameterVariant(nutCatalogId, boltDiaMm, opts.nutVariantId);

  const washerProbe = buildHardwareComponent({
    catalogId: washerCatalogId,
    componentId: `${assemblyId}:washer-probe`,
    variantId: washerVariant,
    customMaterial: opts.customMaterial,
  });
  const washerTM = (washerProbe.universal!.geometry.thickness_mm ?? 4) / 1000;

  const nutProbe = buildHardwareComponent({
    catalogId: nutCatalogId,
    componentId: `${assemblyId}:nut-probe`,
    variantId: nutVariant,
    customMaterial: opts.customMaterial,
  });
  const nutHM = (nutProbe.universal!.geometry.nut_height_mm ?? nutProbe.universal!.geometry.thickness_mm ?? 18) / 1000;

  const topFaceZ = plateTM * 0.5;
  const botFaceZ = -plateTM * 0.5;
  const topBearingZ = topFaceZ + (includeTopWasher ? washerTM : 0);
  const botBearingZ = botFaceZ - (includeBottomWasher ? washerTM : 0);
  const boltCenterZ = topBearingZ - boltLenM * 0.5;
  const topWasherZ = topFaceZ + washerTM * 0.5;
  const botWasherZ = botFaceZ - washerTM * 0.5;
  const nutCenterZ = botBearingZ - nutHM * 0.5;

  const components: EditableModelComponent[] = [plateComp];
  const counts = { plate: 1, bolt: 0, washer: 0, nut: 0 };

  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      const ox = (c - (cols - 1) / 2) * pxM;
      const oy = (r - (rows - 1) / 2) * pyM;
      const tag = `r${r + 1}c${c + 1}`;
      const holeTopSnap = `hole-${tag}-top`;
      const holeBotSnap = `hole-${tag}-bot`;
      const boltId = `${assemblyId}:bolt-${tag}`;

      const boltComp = buildHardwareComponent({
        catalogId: boltCatalogId,
        componentId: boltId,
        variantId: boltVariantId,
        positionM: translateLocal(originM, [ox, oy, boltCenterZ], rotationDeg),
        rotationDeg,
        customDimensions: opts.customBoltDimensions,
        customMaterial: opts.customMaterial,
        customNote: opts.customNote,
        hostComponentId: plateId,
        assemblyId,
        assemblyRole: "bolt",
        parentId: plateId,
        nameOverride: `Bolt ${tag.toUpperCase()} (${boltVariantId})`,
        requestedLod: opts.requestedLod ?? 400,
      });
      boltComp.universal!.connections.constraints = [
        {
          constraint_type: "bolt_hole",
          target_component_id: plateId,
          target_snap_id: holeTopSnap,
          local_snap_id: "bearing-plane",
          offset_m: [0, 0, 0],
        },
      ];
      components.push(boltComp);
      counts.bolt += 1;

      if (includeTopWasher) {
        const wTop = buildHardwareComponent({
          catalogId: washerCatalogId,
          componentId: `${assemblyId}:washer-top-${tag}`,
          variantId: washerVariant,
          positionM: translateLocal(originM, [ox, oy, topWasherZ], rotationDeg),
          rotationDeg,
          customMaterial: opts.customMaterial,
          hostComponentId: boltId,
          assemblyId,
          assemblyRole: "washer_top",
          parentId: plateId,
          nameOverride: `Top Washer ${tag.toUpperCase()} (${washerVariant ?? "STD"})`,
          requestedLod: opts.requestedLod ?? 400,
        });
        wTop.universal!.connections.constraints = [
          {
            constraint_type: "mate_plane",
            target_component_id: plateId,
            target_snap_id: holeTopSnap,
            local_snap_id: "mate-bottom",
            offset_m: [0, 0, 0],
          },
        ];
        components.push(wTop);
        counts.washer += 1;
      }

      if (includeBottomWasher) {
        const wBot = buildHardwareComponent({
          catalogId: washerCatalogId,
          componentId: `${assemblyId}:washer-bot-${tag}`,
          variantId: washerVariant,
          positionM: translateLocal(originM, [ox, oy, botWasherZ], rotationDeg),
          rotationDeg,
          customMaterial: opts.customMaterial,
          hostComponentId: boltId,
          assemblyId,
          assemblyRole: "washer_bottom",
          parentId: plateId,
          nameOverride: `Bottom Washer ${tag.toUpperCase()} (${washerVariant ?? "STD"})`,
          requestedLod: opts.requestedLod ?? 400,
        });
        wBot.universal!.connections.constraints = [
          {
            constraint_type: "mate_plane",
            target_component_id: plateId,
            target_snap_id: holeBotSnap,
            local_snap_id: "mate-top",
            offset_m: [0, 0, 0],
          },
        ];
        components.push(wBot);
        counts.washer += 1;
      }

      if (includeNut) {
        const nutComp = buildHardwareComponent({
          catalogId: nutCatalogId,
          componentId: `${assemblyId}:nut-${tag}`,
          variantId: nutVariant,
          positionM: translateLocal(originM, [ox, oy, nutCenterZ], rotationDeg),
          rotationDeg,
          customMaterial: opts.customMaterial,
          hostComponentId: boltId,
          assemblyId,
          assemblyRole: "nut",
          parentId: plateId,
          nameOverride: `Hex Nut ${tag.toUpperCase()} (${nutVariant ?? "STD"})`,
          requestedLod: opts.requestedLod ?? 400,
        });
        nutComp.universal!.connections.constraints = [
          {
            constraint_type: "mate_plane",
            target_component_id: boltId,
            target_snap_id: "shank-tip",
            local_snap_id: "mate-top",
            offset_m: [0, 0, 0],
          },
        ];
        components.push(nutComp);
        counts.nut += 1;
      }
    }
  }

  const totalMassKg = Number(
    components.reduce((sum, c) => sum + (c.universal?.quantities.mass_kg ?? 0), 0).toFixed(4),
  );

  return {
    assemblyId,
    spec: normalizedSpec,
    components,
    summary: {
      totalComponents: components.length,
      counts,
      totalMassKg,
      boltGrid: `${rows}x${cols}`,
      washerVariant,
      nutVariant,
    },
  };
}

export function generateHardwareArray(opts: HardwareArrayOptions): EditableModelComponent[] {
  const arrayId = opts.arrayId ?? "arr-hardware-01";
  const rows = Math.max(1, opts.rows ?? 1);
  const cols = Math.max(1, opts.cols ?? 4);
  const spacingXM = opts.spacingXM ?? 0.15;
  const spacingYM = opts.spacingYM ?? 0.15;
  const centered = opts.centered ?? true;
  const originM = opts.originM ?? [0, 0, 0];
  const rotationDeg = opts.rotationDeg ?? [0, 0, 0];

  const items: EditableModelComponent[] = [];
  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      const ox = (centered ? c - (cols - 1) / 2 : c) * spacingXM;
      const oy = (centered ? r - (rows - 1) / 2 : r) * spacingYM;
      items.push(
        buildHardwareComponent({
          catalogId: opts.catalogId,
          componentId: `${arrayId}:r${r + 1}c${c + 1}`,
          variantId: opts.variantId,
          positionM: translateLocal(originM, [ox, oy, 0], rotationDeg),
          rotationDeg,
          customDimensions: opts.customDimensions,
          customMaterial: opts.customMaterial,
          hostComponentId: opts.hostComponentId,
          assemblyId: opts.assemblyId ?? arrayId,
          assemblyRole: "array_member",
          requestedLod: opts.requestedLod ?? 400,
        }),
      );
    }
  }
  return items;
}

export function replaceHardwareVariant(
  component: EditableModelComponent,
  opts: {
    newVariantId?: string;
    newCatalogId?: string;
    customDimensions?: Partial<UniversalComponentData["geometry"]> | null;
    customMaterial?: Partial<UniversalComponentData["material"]> | null;
    customNote?: string | null;
  },
): EditableModelComponent {
  const catalogId =
    opts.newCatalogId ??
    component.universal?.identity.catalog_id ??
    (typeof component.metadata?.catalog_id === "string" ? component.metadata.catalog_id : "");
  if (!catalogId) return component;

  const rebuilt = buildHardwareComponent({
    catalogId,
    componentId: component.id,
    variantId: opts.newVariantId ?? component.universal?.identity.variant,
    positionM: component.transform.position,
    rotationDeg: component.transform.rotation_deg,
    customDimensions: opts.customDimensions,
    customMaterial: opts.customMaterial,
    customNote: opts.customNote,
    hostComponentId: component.universal?.connections?.host_component_id,
    assemblyId: component.universal?.construction?.assembly_id,
    assemblyRole: component.universal?.construction?.assembly_role,
    parentId: component.parent_id,
    count: component.universal?.quantities?.count ?? 1,
    requestedLod: component.universal?.bim?.requested_lod ?? 400,
  });

  if (rebuilt.universal && component.universal) {
    rebuilt.universal.identity.revision = (component.universal.identity?.revision ?? 1) + 1;
    const constraints = component.universal.connections?.constraints;
    if (Array.isArray(constraints) && constraints.length > 0 && rebuilt.universal.connections) {
      rebuilt.universal.connections.constraints = structuredClone(constraints);
    }
  }
  if (component.metadata?.assembly_spec) {
    rebuilt.metadata = { ...(rebuilt.metadata ?? {}), assembly_spec: structuredClone(component.metadata.assembly_spec) };
  }
  return rebuilt;
}

export function regenerateBoltedPlateAssembliesInDoc(
  doc: EditableModelDocument,
  targetAssemblyId?: string,
): EditableModelDocument {
  const platesByAsm = new Map<string, EditableModelComponent>();
  for (const comp of doc.components) {
    const asmId = comp.universal?.construction?.assembly_id ?? (comp.metadata?.assembly_id as string | undefined);
    const role = comp.universal?.construction?.assembly_role ?? (comp.metadata?.assembly_role as string | undefined);
    if (asmId && role === "plate" && comp.metadata?.assembly_spec && (!targetAssemblyId || asmId === targetAssemblyId)) {
      platesByAsm.set(asmId, comp);
    }
  }
  if (platesByAsm.size === 0) return doc;

  const rebuiltMap = new Map<string, EditableModelComponent[]>();
  for (const [asmId, plateComp] of platesByAsm.entries()) {
    const spec = structuredClone(plateComp.metadata!.assembly_spec) as BoltedPlateAssemblyOptions;
    spec.originM = [...plateComp.transform.position] as [number, number, number];
    spec.rotationDeg = [...plateComp.transform.rotation_deg] as [number, number, number];

    const u = plateComp.universal;
    if (u) {
      if (u.identity?.variant) spec.plateVariantId = u.identity.variant;
      if (u.geometry?.dimension_source === "custom") {
        spec.customPlateDimensions = {
          width_mm: u.geometry.width_mm,
          height_mm: u.geometry.height_mm,
          thickness_mm: u.geometry.thickness_mm,
          hole_dia_mm: u.geometry.hole_dia_mm,
          hole_rows: u.geometry.hole_rows,
          hole_cols: u.geometry.hole_cols,
          pitch_x_mm: u.geometry.pitch_x_mm,
          pitch_y_mm: u.geometry.pitch_y_mm,
        };
        spec.rows = u.geometry.hole_rows ?? spec.rows;
        spec.cols = u.geometry.hole_cols ?? spec.cols;
      }
    }

    const gen = generateBoltedPlateAssembly(spec);
    const prevRev = u?.identity?.revision ?? 1;
    for (const item of gen.components) {
      if (item.universal) {
        item.universal.identity.revision = prevRev + 1;
      }
    }
    rebuiltMap.set(asmId, gen.components);
  }

  const nextComponents: EditableModelComponent[] = [];
  const emittedAsms = new Set<string>();
  for (const comp of doc.components) {
    const asmId = comp.universal?.construction?.assembly_id ?? (comp.metadata?.assembly_id as string | undefined);
    if (asmId && rebuiltMap.has(asmId)) {
      if (!emittedAsms.has(asmId)) {
        nextComponents.push(...rebuiltMap.get(asmId)!);
        emittedAsms.add(asmId);
      }
      continue;
    }
    nextComponents.push(syncUniversalComponentEdits(comp));
  }

  return {
    ...doc,
    components: nextComponents,
  };
}

export { computeSnapPoints };
