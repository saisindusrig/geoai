/** Presentation palette for the illustrative homepage model, not engineering data. */
export const SCENE = {
  paper: "#ffffff",
  limestone: "#d9dfe3",
  chalk: "#f4f6f8",
  contour: "#648894",
  concrete: "#e2e6e8",
  concreteEdge: "#ffffff",
  footing: "#94a3b8",
  steel: "#334e5c",
  asphalt: "#334155",
  ink: "#0f172a",
  teal: "#0f766e",
  tealBright: "#0d9488",
  water: "#2c7a8c",
  waterEdge: "#bae6fd",
} as const;

export const TERRAIN_PALETTES = {
  limestone: { label: "Limestone", stone: "#d9dfe3", chalk: "#f4f6f8", contour: "#648894" },
  verdant: { label: "Verdant", stone: "#b8cbbd", chalk: "#e2ece4", contour: "#4d7c68" },
  terracotta: { label: "Terracotta", stone: "#d6b5a9", chalk: "#f0dfd8", contour: "#9a6354" },
} as const;
export type TerrainPalette = keyof typeof TERRAIN_PALETTES;

export const STRUCTURE_FINISHES = {
  concrete: { label: "Concrete", concrete: "#e2e6e8", footing: "#94a3b8", steel: "#334e5c", asphalt: "#334155" },
  copper: { label: "Copper", concrete: "#e0c2b6", footing: "#b08475", steel: "#6e4b45", asphalt: "#473b3c" },
  graphite: { label: "Graphite", concrete: "#cbd5e1", footing: "#64748b", steel: "#1e293b", asphalt: "#1e293b" },
} as const;
export type StructureFinish = keyof typeof STRUCTURE_FINISHES;
