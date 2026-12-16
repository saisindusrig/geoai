import { Color } from "three";
import type { EditableModelComponent } from "./types";
import { componentRole } from "./component-presentation";

export interface DisplayMaterialResult {
  color: string;
  finish: string;
  opacity?: number;
}

const safeColor = (raw: unknown, fallback: string): string => {
  if (typeof raw === "string" && raw.trim().length > 0) {
    const trimmed = raw.trim();
    if (/^#([0-9a-f]{3}|[0-9a-f]{6}|[0-9a-f]{8})$/i.test(trimmed) || /^rgba?\(/i.test(trimmed)) {
      return trimmed;
    }
  }
  return fallback;
};

/** Presentation palette only. Never use this classification in analysis or exports. */
export function displayMaterial(component: EditableModelComponent): DisplayMaterialResult {
  const mat = (component.material ?? {}) as {
    name?: string;
    color?: string;
    family?: string;
    opacity?: number;
  };
  const uniAppearance = (component as unknown as {
    universal?: { visualization?: { appearance?: { color?: string; opacity?: number } } };
  }).universal?.visualization?.appearance;
  const rawColor = mat.color ?? uniAppearance?.color;
  const rawOpacity =
    typeof mat.opacity === "number"
      ? mat.opacity
      : typeof uniAppearance?.opacity === "number"
        ? uniAppearance.opacity
        : undefined;

  const tint = (targetHex: string, weight = 0.78) => {
    const baseHex = safeColor(rawColor, targetHex);
    try {
      return new Color(baseHex).lerp(new Color(targetHex), weight).getStyle();
    } catch {
      return targetHex;
    }
  };

  const name = `${mat.name || ""} ${mat.family || ""} ${component.material_family || ""} ${component.name || ""}`.toLowerCase();
  const category = (component.category || "").toLowerCase();
  const role = componentRole(component);
  const combined = `${category} ${role} ${name}`;

  // Familiar role finishes are illustrative, including conceptual components.
  // Authored material declarations are unchanged and never certified here.
  if (/rebar|reinforcement|stirrup|bar_cage/.test(combined)) {
    return { color: safeColor(rawColor, "#a85432"), finish: "Ribbed reinforcing steel" };
  }
  if (/glaz|glass|curtain|skylight|atrium_glass|window/.test(combined)) {
    return {
      color: tint("#8cc8e8", 0.48),
      finish: "Architectural structural glazing",
      opacity: rawOpacity !== undefined && rawOpacity > 0 && rawOpacity < 1 ? rawOpacity : 0.42,
    };
  }
  if (/zinc|standing.?seam|cladding|louver|roofing|metal_roof|acp/.test(combined)) {
    return { color: tint("#8894a0", 0.52), finish: "Standing-seam architectural zinc" };
  }
  if (/shell|membrane|canopy|folded_plate|dome/.test(combined)) {
    return { color: tint("#97a3b0", 0.45), finish: "Architectural roof shell" };
  }
  if (/soil|earth|ground|terrain|excavation|backfill/.test(combined)) {
    return { color: tint("#997653"), finish: "Soil appearance" };
  }
  if (/slab|foundation|footing|pile|caisson|plinth|tie_beam/.test(combined)) {
    return { color: tint(combined.includes("slab") ? "#d6d0c1" : "#b4ac9b"), finish: "Concrete-style appearance" };
  }
  if (/base.?plate|connection|gusset|endplate|mero|bolt/.test(combined)) {
    return { color: tint("#9aa3ab", 0.65), finish: "Connection appearance" };
  }
  if (/column|pier|pedestal/.test(role)) {
    if (/\b(concrete|rc|rcc)\b/.test(name)) {
      return { color: tint("#b5b4aa", 0.68), finish: "Concrete column appearance" };
    }
    return { color: tint("#587b96"), finish: "Steel-style column appearance" };
  }
  if (/beam|arch|rib|purlin|truss|brace|strut|girder|cantilever|chord/.test(combined)) {
    if (/\b(concrete|rc|rcc)\b/.test(name)) {
      return { color: tint("#b5b4aa", 0.68), finish: "Concrete beam appearance" };
    }
    return { color: tint("#647d92", 0.62), finish: "Steel-style beam appearance" };
  }
  if (/stair/.test(role)) return { color: tint("#b3bfc0"), finish: "Stair appearance" };
  if (/timber|glulam|clt|wood/.test(combined)) return { color: tint("#9c7248", 0.48), finish: "Engineered timber appearance" };
  if (/\b(concrete|rc|rcc)\b/.test(name)) return { color: tint("#b5b4aa"), finish: "Concrete appearance" };
  if (/\b(steel|metal)\b/.test(name)) return { color: tint("#829bb2"), finish: "Steel appearance" };
  if (/\b(concept|conceptual|placeholder)\b/.test(name)) return { color: tint("#8bacc5"), finish: "Conceptual appearance" };
  return {
    color: safeColor(rawColor, "#64748b"),
    finish: "Authored appearance",
    opacity: rawOpacity,
  };
}
