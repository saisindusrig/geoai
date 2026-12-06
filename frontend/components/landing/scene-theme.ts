/** Realistic architectural & civil engineering material palette. */
export const SCENE = {
  paper: "#ffffff",
  pebble: "#94a0ad",
  soil: "#e4e9ee",
  slope: "#d0d7df",
  rock: "#aab4bf",
  chalk: "#eef2f6",
  contour: "#5b6b7a",
  concrete: "#9e9990",
  concreteEdge: "#b3aea5",
  footing: "#757068",
  steel: "#2c343e",
  hardware: "#48515c",
  copperAccent: "#a86b43",
  asphalt: "#272c33",
  ink: "#0f172a",
  teal: "#0f766e",
  tealBright: "#14b8a6",
  waterDeep: "#183545",
  waterShallow: "#3f6473",
  waterSky: "#cbd5e1",
  waterEdge: "#94a3b8",
} as const;

export type TerrainPalette = "natural";
export type StructureFinish = "concrete";
