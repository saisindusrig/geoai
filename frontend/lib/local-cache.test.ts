// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import {
  clearLocalCache,
  formatCacheBytes,
  getLocalCacheEntry,
  getLocalCacheStats,
  putLocalCacheEntry,
} from "./local-cache";

describe("local-cache", () => {
  it("formats cache byte sizes cleanly", () => {
    expect(formatCacheBytes(0)).toBe("0 B");
    expect(formatCacheBytes(512)).toBe("512 B");
    expect(formatCacheBytes(2048)).toBe("2.0 KB");
    expect(formatCacheBytes(5 * 1024 * 1024)).toBe("5.0 MB");
  });

  it("degrades safely when IndexedDB is unavailable in jsdom", async () => {
    const stats = await getLocalCacheStats(16 * 1024 * 1024);
    expect(stats.supported).toBe(false);
    expect(stats.usedBytes).toBe(0);
    expect(stats.budgetBytes).toBeGreaterThan(0);

    expect(await getLocalCacheEntry("missing")).toBeNull();
    expect(await putLocalCacheEntry("k", { a: 1 }, 1024)).toBe(false);
    expect(await clearLocalCache()).toBe(false);
  });
});
