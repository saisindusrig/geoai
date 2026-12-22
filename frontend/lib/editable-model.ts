import type {
  EditableModelComponent,
  EditableModelDocument,
  GeometrySpec,
  ModelImpact,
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

const vec3 = (value: unknown, fallback: [number, number, number]): [number, number, number] =>
  Array.isArray(value) && value.length === 3
    ? [Number(value[0]), Number(value[1]), Number(value[2])]
    : fallback;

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
  // Visual-only concepts exclude every member from quantities. Zero would
  // imply a measured absence of material or cost, rather than unavailable data.
  if (
    document.components.length &&
    document.components.every(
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
  for (const component of document.components) {
    const matFam = (component.universal?.material?.family || component.material_family || "").toLowerCase();
    const hostCid = component.universal?.connections?.host_component_id;
    if (matFam === "rebar" && hostCid) {
      concreteWithModeledRebar.add(hostCid);
    }
  }
  for (const component of document.components) {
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
