import type { RenderResolution } from "@/lib/bim-lod-4d";

export type ViewportEngineId = "three" | "cesium" | "cad2d";

export const LOD_TIER_LABEL_BY_RESOLUTION: Record<RenderResolution, string> = {
  simplified: "LOD-200 Simplified",
  standard: "LOD-300 Standard",
  detailed: "LOD-350 Detailed",
};

export const CESIUM_SSE_BY_RESOLUTION: Record<RenderResolution, number> = {
  simplified: 32,
  standard: 8,
  detailed: 2,
};

export interface ViewportLodSlice {
  renderResolution: RenderResolution;
  activeEngine: ViewportEngineId;
  loadingProgressPct: number;
  instancedDrawCalls: number;
  instancedElementCount: number;
  activeCameraDistanceM: number;
  lodTierLabel: string;
  setRenderResolution: (resolution: RenderResolution) => void;
  setActiveEngine: (engine: ViewportEngineId) => void;
  setLodMetrics: (
    metrics: Partial<
      Pick<
        ViewportLodSlice,
        | "loadingProgressPct"
        | "instancedDrawCalls"
        | "instancedElementCount"
        | "activeCameraDistanceM"
        | "lodTierLabel"
        | "activeEngine"
      >
    >,
  ) => void;
  resetViewportLod: () => void;
}

export const INITIAL_VIEWPORT_LOD_STATE = {
  renderResolution: "detailed" as RenderResolution,
  activeEngine: "three" as ViewportEngineId,
  loadingProgressPct: 100,
  instancedDrawCalls: 0,
  instancedElementCount: 0,
  activeCameraDistanceM: 0,
  lodTierLabel: "LOD-350 Detailed",
};

type SetState<T> = (partial: Partial<T> | ((state: T) => Partial<T>)) => void;

export function createViewportLodSlice<T extends ViewportLodSlice>(
  set: SetState<T>,
): ViewportLodSlice {
  return {
    ...INITIAL_VIEWPORT_LOD_STATE,
    setRenderResolution: (renderResolution) =>
      set({
        renderResolution,
        lodTierLabel: LOD_TIER_LABEL_BY_RESOLUTION[renderResolution] ?? "LOD-350 Detailed",
      } as Partial<T>),
    setActiveEngine: (activeEngine) => set({ activeEngine } as Partial<T>),
    setLodMetrics: (metrics) => set(metrics as Partial<T>),
    resetViewportLod: () => set({ ...INITIAL_VIEWPORT_LOD_STATE } as Partial<T>),
  };
}
