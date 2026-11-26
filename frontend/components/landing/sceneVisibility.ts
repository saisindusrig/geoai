import type { TerrainState } from "./EngineeringTerrain";

/** Visibility of illustrative overlays only; never reads project/model data. */
export function sceneOverlayVisibility(state: TerrainState, elapsed: number, finalElapsed: number) {
  const type = state.stage === 5 ? state.system : 1;
  return {
    alignment: state.alignment && (state.stage !== 5 || type === 1),
    alternatives: state.alignment && state.stage === 3,
    boundary: state.terrain && (state.stage === 1 || state.stage === 2 || (state.stage === 12 && finalElapsed < 4)),
    nodes: (state.reduced || elapsed > 1) && state.terrain && (state.stage !== 12 || finalElapsed < 5),
  };
}
