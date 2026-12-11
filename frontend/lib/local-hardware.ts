/**
 * Presentation and local-compute capability hints detected from the user's browser.
 * Never stored in engineering models or sent to calculation APIs.
 */

export type MemoryTier = "low" | "standard" | "high";
export type GpuTier = "software" | "integrated" | "discrete" | "unknown";
export type RecommendedGraphicsQuality = "performance" | "balanced" | "high";

export type LocalHardwareProfile = {
  cpuCores: number;
  workerPoolSize: number;
  deviceMemoryGb: number | null;
  memoryTier: MemoryTier;
  gpuVendor: string | null;
  gpuRenderer: string | null;
  gpuTier: GpuTier;
  maxTextureSize: number | null;
  webgl2: boolean;
  webgpu: boolean;
  meshCacheBudgetBytes: number;
  indexedDbCacheBudgetBytes: number;
  recommendedQuality: RecommendedGraphicsQuality;
};

const MB = 1024 * 1024;

const SOFTWARE_GPU_RE = /swiftshader|llvmpipe|softpipe|microsoft basic render|mesa offscreen|virtualbox|vmware/i;
const DISCRETE_GPU_RE = /nvidia|geforce|rtx|gtx|quadro|tesla|radeon rx|radeon pro|firepro|intel\(r\) arc|arc a\d|apple m[1-9]|apple gpu/i;
const INTEGRATED_GPU_RE = /intel|uhd|iris|hd graphics|radeon\(tm\)|vega|adreno|mali|powervr|angle/i;

export function classifyMemoryTier(deviceMemoryGb: number | null): MemoryTier {
  if (deviceMemoryGb === null || !Number.isFinite(deviceMemoryGb) || deviceMemoryGb <= 0) {
    return "standard";
  }
  if (deviceMemoryGb <= 4) return "low";
  if (deviceMemoryGb >= 16) return "high";
  return "standard";
}

export function classifyGpuTier(renderer: string | null, maxTextureSize: number | null): GpuTier {
  if (!renderer) {
    if (maxTextureSize !== null && maxTextureSize >= 16384) return "discrete";
    return "unknown";
  }
  if (SOFTWARE_GPU_RE.test(renderer)) return "software";
  if (DISCRETE_GPU_RE.test(renderer)) return "discrete";
  if (INTEGRATED_GPU_RE.test(renderer)) return "integrated";
  if (maxTextureSize !== null && maxTextureSize >= 16384) return "discrete";
  return "unknown";
}

export function computeWorkerPoolSize(cpuCores: number): number {
  const safeCores = Number.isFinite(cpuCores) && cpuCores > 0 ? Math.floor(cpuCores) : 4;
  return Math.max(1, Math.min(4, safeCores - 1));
}

export function computeCacheBudgets(memoryTier: MemoryTier): {
  meshCacheBudgetBytes: number;
  indexedDbCacheBudgetBytes: number;
} {
  if (memoryTier === "low") {
    return { meshCacheBudgetBytes: 128 * MB, indexedDbCacheBudgetBytes: 64 * MB };
  }
  if (memoryTier === "high") {
    return { meshCacheBudgetBytes: 512 * MB, indexedDbCacheBudgetBytes: 250 * MB };
  }
  return { meshCacheBudgetBytes: 256 * MB, indexedDbCacheBudgetBytes: 150 * MB };
}

export function recommendGraphicsQuality(
  gpuTier: GpuTier,
  memoryTier: MemoryTier,
  webgl2: boolean,
): RecommendedGraphicsQuality {
  if (!webgl2 || gpuTier === "software" || memoryTier === "low") {
    return "performance";
  }
  if (gpuTier === "discrete") {
    return "high";
  }
  return "balanced";
}

function probeWebGL(): {
  webgl2: boolean;
  gpuVendor: string | null;
  gpuRenderer: string | null;
  maxTextureSize: number | null;
} {
  if (typeof document === "undefined") {
    return { webgl2: false, gpuVendor: null, gpuRenderer: null, maxTextureSize: null };
  }
  try {
    const canvas = document.createElement("canvas");
    const gl2 = canvas.getContext("webgl2", { powerPreference: "high-performance" });
    const gl = gl2 ?? canvas.getContext("webgl", { powerPreference: "high-performance" });
    if (!gl) {
      return { webgl2: false, gpuVendor: null, gpuRenderer: null, maxTextureSize: null };
    }
    const debugInfo = gl.getExtension("WEBGL_debug_renderer_info");
    const rawVendor = debugInfo
      ? gl.getParameter(debugInfo.UNMASKED_VENDOR_WEBGL)
      : gl.getParameter(gl.VENDOR);
    const rawRenderer = debugInfo
      ? gl.getParameter(debugInfo.UNMASKED_RENDERER_WEBGL)
      : gl.getParameter(gl.RENDERER);
    const maxTex = gl.getParameter(gl.MAX_TEXTURE_SIZE);
    const loseExt = gl.getExtension("WEBGL_lose_context");
    loseExt?.loseContext();
    return {
      webgl2: Boolean(gl2),
      gpuVendor: typeof rawVendor === "string" && rawVendor.trim() ? rawVendor.trim() : null,
      gpuRenderer: typeof rawRenderer === "string" && rawRenderer.trim() ? rawRenderer.trim() : null,
      maxTextureSize: typeof maxTex === "number" && Number.isFinite(maxTex) ? maxTex : null,
    };
  } catch {
    return { webgl2: false, gpuVendor: null, gpuRenderer: null, maxTextureSize: null };
  }
}

async function probeWebGPU(): Promise<boolean> {
  if (typeof navigator === "undefined") return false;
  const nav = navigator as Navigator & { gpu?: { requestAdapter?: () => Promise<unknown> } };
  if (!nav.gpu || typeof nav.gpu.requestAdapter !== "function") return false;
  try {
    const adapter = await nav.gpu.requestAdapter();
    return Boolean(adapter);
  } catch {
    return false;
  }
}

let cachedProfile: LocalHardwareProfile | null = null;
let inflightDetection: Promise<LocalHardwareProfile> | null = null;

export function detectLocalHardwareSync(): LocalHardwareProfile {
  if (cachedProfile) return cachedProfile;

  const nav = typeof navigator !== "undefined"
    ? (navigator as Navigator & { deviceMemory?: number })
    : null;
  const cpuCores = typeof nav?.hardwareConcurrency === "number" && nav.hardwareConcurrency > 0
    ? Math.floor(nav.hardwareConcurrency)
    : 4;
  const deviceMemoryGb = typeof nav?.deviceMemory === "number" && Number.isFinite(nav.deviceMemory)
    ? nav.deviceMemory
    : null;

  const memoryTier = classifyMemoryTier(deviceMemoryGb);
  const { webgl2, gpuVendor, gpuRenderer, maxTextureSize } = probeWebGL();
  const gpuTier = classifyGpuTier(gpuRenderer, maxTextureSize);
  const budgets = computeCacheBudgets(memoryTier);

  const profile: LocalHardwareProfile = {
    cpuCores,
    workerPoolSize: computeWorkerPoolSize(cpuCores),
    deviceMemoryGb,
    memoryTier,
    gpuVendor,
    gpuRenderer,
    gpuTier,
    maxTextureSize,
    webgl2,
    webgpu: false,
    ...budgets,
    recommendedQuality: recommendGraphicsQuality(gpuTier, memoryTier, webgl2),
  };

  if (typeof window !== "undefined") {
    cachedProfile = profile;
  }
  return profile;
}

export async function detectLocalHardware(): Promise<LocalHardwareProfile> {
  if (cachedProfile && cachedProfile.webgpu) return cachedProfile;
  if (inflightDetection) return inflightDetection;

  inflightDetection = (async () => {
    const base = detectLocalHardwareSync();
    const webgpu = await probeWebGPU();
    const next: LocalHardwareProfile = { ...base, webgpu };
    if (typeof window !== "undefined") {
      cachedProfile = next;
    }
    return next;
  })();

  try {
    return await inflightDetection;
  } finally {
    inflightDetection = null;
  }
}

export function getCachedLocalHardware(): LocalHardwareProfile | null {
  return cachedProfile;
}

export function resetLocalHardwareCache(): void {
  cachedProfile = null;
  inflightDetection = null;
}
