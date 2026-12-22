import * as THREE from "three";
import { mergeWithCreaseNormals, transformPart } from "./cad-math-utils";
import type { EditableModelComponent } from "./types";
import { resolveEffectiveProfile } from "./universal-math";

export function catalogPartGeometry(component: EditableModelComponent): THREE.BufferGeometry | null {
  const universal = component.universal;
  if (!universal?.geometry || !universal.identity) return null;
  const { geometry, identity } = universal;
  const profile = resolveEffectiveProfile(geometry.profile, identity.catalog_id, identity.variant);
  const [envelopeL, envelopeW, envelopeH] = component.geometry.kind === "box" ? component.geometry.size : [1, 1, 1];
  const length = (geometry.length_mm ?? envelopeL * 1000) / 1000;
  const width = (geometry.width_mm ?? envelopeW * 1000) / 1000;
  const height = (geometry.height_mm ?? envelopeH * 1000) / 1000;
  const thickness = geometry.lining_thickness_m ?? (geometry.thickness_mm ?? 12) / 1000;
  const box = (l: number, w: number, h: number, x = 0, y = 0, z = 0) =>
    transformPart(new THREE.BoxGeometry(l, w, h), 0, 0, 0, x, y, z);
  switch (profile) {
    case "rectangular_prism":
    case "aviation_apron_slab":
    case "sports_pitch_slab":
    case "blast_shield_wall":
      return box(length, width, height);
    case "rail_station_platform":
      return mergeWithCreaseNormals([
        box(length, width, height * 0.96, 0, 0, -height * 0.02),
        ...[-1, 1].map(side => box(length, width * 0.05, height * 0.04, 0, side * width * 0.43, height * 0.48)),
      ], 36);
    case "tunnel_cut_cover_box": {
      if (thickness <= 0 || 2 * thickness >= Math.min(width, height)) throw new Error("Cut-and-cover wall thickness leaves no opening");
      const walls = [-(width - thickness) / 2, (width - thickness) / 2];
      if (identity.variant?.includes("TWIN")) walls.push(0);
      return mergeWithCreaseNormals([
        ...[-1, 1].map(side => box(length, width, thickness, 0, 0, side * (height - thickness) / 2)),
        ...walls.map(offset => box(length, thickness, height - 2 * thickness, 0, offset)),
      ], 36);
    }
    case "hyd_stilling_basin": {
      const wall = height * 0.25;
      return mergeWithCreaseNormals([
        box(length, width, wall, 0, 0, (wall - height) / 2),
        ...[-1, 1].map(side => box(length, wall, height - wall, 0, side * (width - wall) / 2, wall / 2)),
        ...[-1, 0, 1].map(index => box(0.09 * length, 0.12 * width, 0.3 * height, 0.15 * length, index * 0.2 * width, -0.1 * height)),
      ], 36);
    }
    case "stepped_seating_tier":
      return mergeWithCreaseNormals(Array.from({ length: 4 }, (_, index) =>
        box(length, width / 4, height * (index + 1) / 4, 0, (index - 1.5) * width / 4, -height / 2 + height * (index + 1) / 8)), 36);
    case "expansion_joint":
      return mergeWithCreaseNormals([
        ...[-1, 1].map(side => box(Math.max(0.08, length * 0.34), width, height, side * length * 0.32)),
        box(Math.max(0.06, length * 0.34), width, height * 0.62),
      ], 36);
    case "bridge_bearing": {
      const radius = Math.max(0.06, Math.min(length, width) * 0.42);
      return mergeWithCreaseNormals([
        ...[-1, 1].map(side => box(length, width, Math.max(0.02, height * 0.24), 0, 0, side * height * 0.38)),
        transformPart(new THREE.CylinderGeometry(radius, radius, Math.max(0.04, height * 0.52), 24), Math.PI / 2, 0, 0),
      ], 36);
    }
    default:
      return null;
  }
}
