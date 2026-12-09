import { describe, expect, it } from "vitest";
import { computeScaleBar, toUtm } from "./utm";

describe("toUtm", () => {
  it("converts Bengaluru coordinates to UTM Zone 43N", () => {
    const utm = toUtm(12.9716, 77.5946);
    expect(utm.zone).toBe(43);
    expect(utm.hemisphere).toBe("N");
    expect(utm.eastingM).toBeGreaterThan(780_000);
    expect(utm.eastingM).toBeLessThan(785_000);
    expect(utm.northingM).toBeGreaterThan(1_434_000);
    expect(utm.northingM).toBeLessThan(1_436_000);
  });

  it("handles southern hemisphere coordinates with false northing", () => {
    const utm = toUtm(-33.8688, 151.2093);
    expect(utm.zone).toBe(56);
    expect(utm.hemisphere).toBe("S");
    expect(utm.northingM).toBeGreaterThan(6_250_000);
  });
});

describe("computeScaleBar", () => {
  it("picks round engineering steps and bounded pixel widths", () => {
    const bar = computeScaleBar(1.2, 88);
    expect(bar).not.toBeNull();
    expect(bar!.meters).toBe(100);
    expect(bar!.label).toBe("100 m");
    expect(bar!.widthPx).toBeGreaterThanOrEqual(28);
    expect(bar!.widthPx).toBeLessThanOrEqual(140);
  });

  it("formats kilometer steps cleanly", () => {
    const bar = computeScaleBar(50, 88);
    expect(bar).not.toBeNull();
    expect(bar!.label).toBe("5 km");
  });

  it("returns null for invalid ground resolution", () => {
    expect(computeScaleBar(0)).toBeNull();
    expect(computeScaleBar(Number.NaN)).toBeNull();
  });
});
