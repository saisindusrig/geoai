import type { LocalHardwareProfile } from "./local-hardware";

/** Presentation-only settings. Never stored in a model or sent to an API. */
export type GraphicsQuality = "auto" | "high" | "balanced" | "performance";
export type GraphicsContextState = "ready" | "lost" | "recovering";

export function resolveEffectiveQuality(
  quality: GraphicsQuality,
  hardware?: LocalHardwareProfile | null,
): Exclude<GraphicsQuality, "auto"> {
  if (quality !== "auto") return quality;
  return hardware?.recommendedQuality ?? "balanced";
}

export function graphicsSettings(
  quality: GraphicsQuality,
  width: number,
  height: number,
  hardware?: LocalHardwareProfile | null,
) {
  const area = Math.max(1, width) * Math.max(1, height);
  if (quality === "auto" && hardware) {
    const resolved = hardware.recommendedQuality;
    const areaScale = Math.max(0.65, Math.min(1, Math.sqrt(1_400_000 / area)));
    if (resolved === "performance") {
      return { scale: Math.min(0.75, areaScale), shadows: false, fxaa: false };
    }
    if (resolved === "high") {
      return { scale: Math.max(1, Math.min(1.25, areaScale * 1.15)), shadows: true, fxaa: true };
    }
    return { scale: areaScale, shadows: false, fxaa: false };
  }
  const scale = quality === "high" ? 1.25 : quality === "performance" ? 0.65
    : quality === "balanced" ? 1 : Math.max(0.65, Math.min(1, Math.sqrt(1_400_000 / area)));
  return { scale, shadows: quality === "high", fxaa: quality === "high" };
}

/** World terrain and 3D tileset LOD thresholds (presentation-only). */
export function terrainLodSettings(
  quality: GraphicsQuality,
  hardware?: LocalHardwareProfile | null,
) {
  const effective = quality === "auto" && hardware ? hardware.recommendedQuality : quality;
  if (effective === "high") {
    const cacheSize = hardware?.memoryTier === "high" ? 1200 : 1000;
    return { globeMaxScreenSpaceError: 0.75, tilesetMaxScreenSpaceError: 2, globeTileCacheSize: cacheSize };
  }
  if (effective === "performance") {
    return { globeMaxScreenSpaceError: 3.5, tilesetMaxScreenSpaceError: 10, globeTileCacheSize: 200 };
  }
  const balancedCache = hardware?.memoryTier === "high" ? 750 : hardware?.memoryTier === "low" ? 250 : 500;
  return { globeMaxScreenSpaceError: 1.25, tilesetMaxScreenSpaceError: 4, globeTileCacheSize: balancedCache };
}
type GraphicsViewer = {
  canvas: HTMLCanvasElement; resolutionScale: number; useBrowserRecommendedResolution: boolean;
  shadows: boolean; useDefaultRenderLoop: boolean; resize(): void; isDestroyed(): boolean;
  scene: { requestRenderMode: boolean; maximumRenderTimeChange: number; requestRender(): void;
    postProcessStages?: { fxaa?: { enabled: boolean } } };
};
export function bindWorkspaceGraphics(
  viewer: GraphicsViewer,
  quality: () => GraphicsQuality,
  context: (state: GraphicsContextState) => void,
  restored: () => void,
  hardware?: () => LocalHardwareProfile | null,
) {
  let disposed = false, lost = false;
  const canvas = viewer.canvas;
  const update = () => {
    if (disposed || lost || viewer.isDestroyed()) return;
    const mode = quality();
    const hw = hardware?.() ?? null;
    const settings = graphicsSettings(mode, canvas.clientWidth, canvas.clientHeight, hw);
    const isLargeScene = canvas.dataset.largeScene === "true";
    const scale = isLargeScene ? Math.min(settings.scale, 1.0) : settings.scale;
    // Bound actual drawing-buffer resolution independently of devicePixelRatio.
    viewer.useBrowserRecommendedResolution = true;
    viewer.resolutionScale = scale;
    const sunShadows = canvas.dataset.sunShadows;
    viewer.shadows = isLargeScene ? false : (sunShadows ? sunShadows !== "OFF" : settings.shadows);
    if (viewer.scene.postProcessStages?.fxaa) {
      viewer.scene.postProcessStages.fxaa.enabled = isLargeScene ? false : settings.fxaa;
    }
    viewer.resize(); viewer.scene.requestRender();
    canvas.dataset.graphicsQuality = mode;
    canvas.dataset.graphicsEffectiveQuality = resolveEffectiveQuality(mode, hw);
    canvas.dataset.graphicsScale = scale.toFixed(3);
  };
  const onLost = (event: Event) => {
    event.preventDefault(); lost = true; viewer.useDefaultRenderLoop = false;
    canvas.dataset.graphicsContext = "lost"; context("lost");
  };
  const onRestored = () => {
    if (disposed) return;
    canvas.dataset.graphicsContext = "recovering"; context("recovering");
    // Recreate through the existing viewer lifecycle; do not reuse invalid GPU resources.
    restored();
  };
  viewer.scene.requestRenderMode = true; viewer.scene.maximumRenderTimeChange = Infinity;
  canvas.addEventListener("webglcontextlost", onLost);
  canvas.addEventListener("webglcontextrestored", onRestored);
  window.addEventListener("resize", update); window.addEventListener("orientationchange", update);
  const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(update);
  observer?.observe(canvas.parentElement ?? canvas);
  canvas.dataset.graphicsContext = "ready"; context("ready"); update();
  return { update, dispose() {
    disposed = true; observer?.disconnect();
    canvas.removeEventListener("webglcontextlost", onLost); canvas.removeEventListener("webglcontextrestored", onRestored);
    window.removeEventListener("resize", update); window.removeEventListener("orientationchange", update);
  } };
}
