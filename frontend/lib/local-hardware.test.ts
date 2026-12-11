// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  classifyGpuTier,
  classifyMemoryTier,
  computeCacheBudgets,
  computeWorkerPoolSize,
  detectLocalHardware,
  detectLocalHardwareSync,
  recommendGraphicsQuality,
  resetLocalHardwareCache,
} from "./local-hardware";

describe("local-hardware", () => {
  afterEach(() => {
    resetLocalHardwareCache();
    vi.unstubAllGlobals();
  });

  it("classifies memory tiers and cache budgets safely", () => {
    expect(classifyMemoryTier(null)).toBe("standard");
    expect(classifyMemoryTier(2)).toBe("low");
    expect(classifyMemoryTier(4)).toBe("low");
    expect(classifyMemoryTier(8)).toBe("standard");
    expect(classifyMemoryTier(16)).toBe("high");

    expect(computeCacheBudgets("low").meshCacheBudgetBytes).toBe(128 * 1024 * 1024);
    expect(computeCacheBudgets("standard").meshCacheBudgetBytes).toBe(256 * 1024 * 1024);
    expect(computeCacheBudgets("high").meshCacheBudgetBytes).toBe(512 * 1024 * 1024);
  });

  it("classifies software, integrated, and discrete GPUs", () => {
    expect(classifyGpuTier("Google SwiftShader", 8192)).toBe("software");
    expect(classifyGpuTier("llvmpipe (LLVM 15.0.7, 256 bits)", 16384)).toBe("software");
    expect(classifyGpuTier("NVIDIA GeForce RTX 4070", 32768)).toBe("discrete");
    expect(classifyGpuTier("Apple M3 Pro", 16384)).toBe("discrete");
    expect(classifyGpuTier("Intel(R) UHD Graphics 630", 16384)).toBe("integrated");
    expect(classifyGpuTier(null, 4096)).toBe("unknown");
  });

  it("sizes worker pools bounded between 1 and 4", () => {
    expect(computeWorkerPoolSize(1)).toBe(1);
    expect(computeWorkerPoolSize(2)).toBe(1);
    expect(computeWorkerPoolSize(4)).toBe(3);
    expect(computeWorkerPoolSize(16)).toBe(4);
  });

  it("recommends graphics quality from GPU, memory, and WebGL2 support", () => {
    expect(recommendGraphicsQuality("discrete", "high", true)).toBe("high");
    expect(recommendGraphicsQuality("discrete", "standard", true)).toBe("high");
    expect(recommendGraphicsQuality("integrated", "standard", true)).toBe("balanced");
    expect(recommendGraphicsQuality("software", "high", true)).toBe("performance");
    expect(recommendGraphicsQuality("discrete", "low", true)).toBe("performance");
    expect(recommendGraphicsQuality("discrete", "high", false)).toBe("performance");
  });

  it("detects WebGPU asynchronously when navigator.gpu is available", async () => {
    Object.defineProperty(navigator, "hardwareConcurrency", { value: 8, configurable: true });
    Object.defineProperty(navigator, "deviceMemory", { value: 16, configurable: true });
    Object.defineProperty(navigator, "gpu", {
      value: { requestAdapter: vi.fn().mockResolvedValue({ name: "mock-adapter" }) },
      configurable: true,
    });

    const syncProfile = detectLocalHardwareSync();
    expect(syncProfile.cpuCores).toBe(8);
    expect(syncProfile.workerPoolSize).toBe(4);
    expect(syncProfile.memoryTier).toBe("high");

    const asyncProfile = await detectLocalHardware();
    expect(asyncProfile.webgpu).toBe(true);
    expect(asyncProfile.cpuCores).toBe(8);
  });
});
