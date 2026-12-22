import type { EditableModelComponent } from "./types";

export type RenderResolution = "simplified" | "standard" | "detailed";
export type Component4DState = "pending" | "active" | "completed" | "stripped";

export interface LodSummaryReadout {
  componentCount: number;
  countsByAchievedLod: Record<number, number>;
  verifiedLod500Count: number;
  lodGapCount: number;
  tbdCount: number;
  totalVolumeM3: number;
  totalMassKg: number;
}

/**
 * Update viewport render resolution across components without ever mutating
 * BIMForum requested_lod, achieved_lod, or engineering quantities.
 */
export function setComponentsRenderResolution(
  components: EditableModelComponent[],
  resolution: RenderResolution,
): EditableModelComponent[] {
  return components.map((comp) => {
    if (!comp.universal) return comp;
    return {
      ...comp,
      universal: {
        ...comp.universal,
        bim: {
          ...comp.universal.bim,
          render_resolution: resolution,
        },
      },
    };
  });
}

export function summarizeLodDistribution(components: EditableModelComponent[]): LodSummaryReadout {
  const counts: Record<number, number> = { 100: 0, 200: 0, 300: 0, 350: 0, 400: 0, 500: 0 };
  const tiers = [100, 200, 300, 350, 400, 500];
  let verifiedLod500Count = 0;
  let lodGapCount = 0;
  let tbdCount = 0;
  let totalVolumeM3 = 0;
  let totalMassKg = 0;

  for (const comp of components) {
    const u = comp.universal;
    if (!u) continue;
    const req = Number(u.bim?.requested_lod ?? 300);
    const ach = Number(u.bim?.achieved_lod ?? 200);
    const nearest = tiers.reduce((best, cur) => (Math.abs(cur - ach) < Math.abs(best - ach) ? cur : best), 200);
    counts[nearest] = (counts[nearest] ?? 0) + 1;
    if (ach >= 500) verifiedLod500Count += 1;
    if (ach < req) lodGapCount += 1;
    if (u.bim?.lod_tbd_requirement) tbdCount += 1;
    totalVolumeM3 += Number(u.quantities?.volume_m3 ?? 0);
    totalMassKg += Number(u.quantities?.mass_kg ?? 0);
  }

  return {
    componentCount: components.length,
    countsByAchievedLod: counts,
    verifiedLod500Count,
    lodGapCount,
    tbdCount,
    totalVolumeM3: Number(totalVolumeM3.toFixed(6)),
    totalMassKg: Number(totalMassKg.toFixed(4)),
  };
}

export function evaluateComponent4DState(comp: EditableModelComponent, simulationDay: number): Component4DState {
  const c = comp.universal?.construction;
  const installDay = Number(c?.install_day ?? (comp.metadata?.install_day as number | undefined) ?? 1);
  const dur = Number(c?.duration_days ?? 20);
  const removalDay = c?.removal_day ?? (comp.metadata?.removal_day as number | undefined) ?? null;
  const isTemp = Boolean(c?.is_temporary ?? comp.metadata?.is_temporary);

  if (simulationDay < installDay) return "pending";
  if (isTemp && removalDay != null && simulationDay > Number(removalDay)) return "stripped";
  if (simulationDay <= installDay + dur) return "active";
  return "completed";
}
