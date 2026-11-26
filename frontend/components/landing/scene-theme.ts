/** Presentation palette for the illustrative homepage model, not engineering data. */
export const SCENE = {
  paper: "#F5F3EE",
  limestone: "#D8D4C7",
  chalk: "#EEEAE0",
  contour: "#8C9C98",
  concrete: "#DBDDD4",
  concreteEdge: "#F0EEE7",
  footing: "#A8B5AF",
  steel: "#425C65",
  asphalt: "#586C75",
  ink: "#182D35",
  teal: "#26687A",
  water: "#709CA3",
  waterEdge: "#A8C4C5",
} as const;

export const TERRAIN_PALETTES = {
  limestone: { label: "Limestone", stone: "#D8D4C7", chalk: "#EEEAE0", contour: "#8C9C98" },
  verdant: { label: "Verdant", stone: "#839A7A", chalk: "#C5D4B5", contour: "#4B685C" },
  terracotta: { label: "Terracotta", stone: "#B87865", chalk: "#E6B9A0", contour: "#805A56" },
} as const;
export type TerrainPalette = keyof typeof TERRAIN_PALETTES;

export const STRUCTURE_FINISHES = {
  concrete: { label: "Concrete", concrete: "#DBDDD4", footing: "#A8B5AF", steel: "#425C65", asphalt: "#586C75" },
  copper: { label: "Copper", concrete: "#D7A18A", footing: "#A97567", steel: "#795753", asphalt: "#66595A" },
  graphite: { label: "Graphite", concrete: "#A7B0B1", footing: "#75868A", steel: "#33464F", asphalt: "#424F58" },
} as const;
export type StructureFinish = keyof typeof STRUCTURE_FINISHES;
