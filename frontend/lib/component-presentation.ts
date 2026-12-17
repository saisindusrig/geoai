import type { EditableModelComponent } from "./types";

/** Display labels only: never rewrite component identity or saved names. */
export function componentDisplayName(component: EditableModelComponent) {
  if (component.name === "platform-deck") return "Slab";
  const tread=component.id.match(/:tread-(\d+)$/);if(tread)return `Stair ${tread[1].padStart(2,"0")} · tread`;
  const stringer=component.id.match(/:stringer-(.+)$/);if(stringer)return `Stair stringer ${stringer[1]}`;
  const refs=component.metadata?.references;
  const corner=Array.isArray(refs) ? String(refs[0]).match(/column[-:](nw|ne|sw|se)$/i)?.[1]?.toUpperCase() : undefined;
  const role=componentRole(component);
  if(corner && /foundation|footing|base plate|connection/.test(role))return `${/foundation|footing/.test(role)?"Footing":/base plate/.test(role)?"Base plate":"Connection"} ${corner}`;
  return component.name.replace(/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/gi, "")
    .replace(/\s*[·�]\s*body\b/gi, "").replace(/\s*[·�]\s*/g, " ").replace(/[-_]/g, " ")
    .replace(/\s+/g, " ").trim().replace(/\b(ne|nw|se|sw)\b/gi, value => value.toUpperCase()).replace(/\b(north|south|east|west)\b/gi, value=>value[0].toUpperCase()+value.slice(1).toLowerCase()).replace(/^./, value => value.toUpperCase());
}
export function componentRole(component: EditableModelComponent) {
  return String(component.metadata?.attachment_kind ?? component.metadata?.componentRole ?? component.category).replaceAll("_", " ").toLowerCase();
}

export const ENGINEERING_TIER_ORDER = [
  "subsurface_foundation",
  "primary_structural_core",
  "internal_structural_detail",
  "decks_slabs",
  "outer_envelope_finishes",
] as const;

export type EngineeringTier = (typeof ENGINEERING_TIER_ORDER)[number];

export const ENGINEERING_TIER_LABELS: Record<EngineeringTier, string> = {
  subsurface_foundation: "Subsurface & Foundation",
  primary_structural_core: "Primary Structural Core",
  internal_structural_detail: "Internal Structural Detail",
  decks_slabs: "Decks & Slabs",
  outer_envelope_finishes: "Outer Envelope & Finishes",
};

const TIER_BY_LAYER: Record<string, EngineeringTier> = {
  excavation: "subsurface_foundation",
  grading: "subsurface_foundation",
  blinding: "subsurface_foundation",
  piles: "subsurface_foundation",
  pile_caps: "subsurface_foundation",
  footings: "subsurface_foundation",
  raft: "subsurface_foundation",
  plinth_beams: "subsurface_foundation",
  abutments: "subsurface_foundation",
  wingwalls: "subsurface_foundation",
  bedding: "subsurface_foundation",
  backfill: "subsurface_foundation",
  riprap: "subsurface_foundation",
  foundation: "subsurface_foundation",
  foundations: "subsurface_foundation",
  grout_pad: "subsurface_foundation",
  manhole: "subsurface_foundation",
  catch_basin: "subsurface_foundation",
  piers: "primary_structural_core",
  pier_caps: "primary_structural_core",
  bearings: "primary_structural_core",
  columns: "primary_structural_core",
  column: "primary_structural_core",
  beams: "primary_structural_core",
  beam: "primary_structural_core",
  shear_core: "primary_structural_core",
  core: "primary_structural_core",
  girders: "primary_structural_core",
  trusses: "primary_structural_core",
  cables: "primary_structural_core",
  diaphragms: "primary_structural_core",
  bracing: "primary_structural_core",
  concrete: "primary_structural_core",
  steel: "primary_structural_core",
  timber: "primary_structural_core",
  rebar_cages: "internal_structural_detail",
  pt_ducts: "internal_structural_detail",
  anchor_bolts: "internal_structural_detail",
  gussets: "internal_structural_detail",
  gusset_plates: "internal_structural_detail",
  bolts: "internal_structural_detail",
  bolts_fasteners: "internal_structural_detail",
  shear_studs: "internal_structural_detail",
  splice_plates: "internal_structural_detail",
  base_plates: "internal_structural_detail",
  deck: "decks_slabs",
  slabs: "decks_slabs",
  slab: "decks_slabs",
  cantilevers: "decks_slabs",
  stairs: "decks_slabs",
  ramps: "decks_slabs",
  floor_finish: "decks_slabs",
  ceiling_finish: "decks_slabs",
  expansion_joints: "decks_slabs",
  balconies: "decks_slabs",
  asphalt: "outer_envelope_finishes",
  road: "outer_envelope_finishes",
  barriers: "outer_envelope_finishes",
  barrier: "outer_envelope_finishes",
  railings: "outer_envelope_finishes",
  drainage: "outer_envelope_finishes",
  cladding: "outer_envelope_finishes",
  glazing: "outer_envelope_finishes",
  doors: "outer_envelope_finishes",
  roofing: "outer_envelope_finishes",
  lighting: "outer_envelope_finishes",
  street_furniture: "outer_envelope_finishes",
  bollard: "outer_envelope_finishes",
  mep_hvac: "outer_envelope_finishes",
  mep_electrical: "outer_envelope_finishes",
  mep_plumbing: "outer_envelope_finishes",
  mep_fire: "outer_envelope_finishes",
  mep_equipment: "outer_envelope_finishes",
  markings: "outer_envelope_finishes",
  facade: "outer_envelope_finishes",
  pipe_water: "outer_envelope_finishes",
  pipe_drain: "outer_envelope_finishes",
  pipe: "outer_envelope_finishes",
  shoulder: "outer_envelope_finishes",
  wall: "outer_envelope_finishes",
  door: "outer_envelope_finishes",
  window: "outer_envelope_finishes",
  room: "outer_envelope_finishes",
  masonry_walls: "outer_envelope_finishes",
  partitions: "outer_envelope_finishes",
  solar_louvers: "outer_envelope_finishes",
  solar_panels: "outer_envelope_finishes",
  helipad: "outer_envelope_finishes",
};

export function classifyComponentTier(
  categoryOrComponent:
    | string
    | (Pick<EditableModelComponent, "category"> &
        Partial<Pick<EditableModelComponent, "structural_tier" | "universal">>),
): EngineeringTier {
  if (typeof categoryOrComponent !== "string") {
    if (categoryOrComponent.structural_tier) {
      const tier = categoryOrComponent.structural_tier as EngineeringTier;
      if (ENGINEERING_TIER_ORDER.includes(tier)) return tier;
    }
    const xrayTier = categoryOrComponent.universal?.visualization?.xray_layer?.structural_tier as
      | EngineeringTier
      | undefined;
    if (xrayTier && ENGINEERING_TIER_ORDER.includes(xrayTier)) return xrayTier;
  }
  const cat = (typeof categoryOrComponent === "string" ? categoryOrComponent : categoryOrComponent.category).toLowerCase();
  if (TIER_BY_LAYER[cat]) return TIER_BY_LAYER[cat];
  if (/rebar|pt_duct|gusset|splice|bolt|fastener|anchor|shear_stud|base_plate/.test(cat)) {
    return "internal_structural_detail";
  }
  if (/excav|blinding|grout_pad|manhole|catch_basin|pile|footing|raft|plinth|abutment|wingwall|found|backfill|bedding|grading/.test(cat)) {
    return "subsurface_foundation";
  }
  if (/deck|slab|stair|ramp|floor_finish|ceiling_finish|cantilever|expansion_joint|balcony/.test(cat)) {
    return "decks_slabs";
  }
  if (/asphalt|road|barrier|railing|drain|cladding|glaz|roof|lighting|street_furniture|bollard|mep_hvac|mep_electrical|mep_plumbing|mep_fire|mep_|marking|facade|shoulder|pipe|wall|door|window|room/.test(cat)) {
    return "outer_envelope_finishes";
  }
  return "primary_structural_core";
}

const FOUNDATION_CATEGORIES = new Set([
  "piles",
  "pile_caps",
  "footings",
  "raft",
  "plinth_beams",
  "abutments",
  "wingwalls",
  "foundation",
  "foundations",
]);

export function isFoundationComponent(component: Pick<EditableModelComponent, "category">): boolean {
  const cat = component.category.toLowerCase();
  return FOUNDATION_CATEGORIES.has(cat) || /pile|footing|raft|foundation/.test(cat);
}
