import { describe, expect, it } from "vitest";
import { computeCutFill, generateBoundaryGrid, sampleLineStations } from "./earthwork";

describe("sampleLineStations", () => {
  it("interpolates evenly spaced chainage stations along a line", () => {
    const stations = sampleLineStations([[77.59, 12.97], [77.60, 12.97]], 5);
    expect(stations).toHaveLength(5);
    expect(stations[0].distanceM).toBe(0);
    expect(stations[4].distanceM).toBeGreaterThan(1000);
    expect(stations[2].lng).toBeCloseTo(77.595, 5);
  });
});

describe("generateBoundaryGrid", () => {
  it("generates interior sample points and positive cell area for a square polygon", () => {
    const ring: [number, number][] = [
      [77.59, 12.97],
      [77.592, 12.97],
      [77.592, 12.972],
      [77.59, 12.972],
      [77.59, 12.97],
    ];
    const { points, cellAreaM2 } = generateBoundaryGrid(ring, 4);
    expect(points.length).toBe(16);
    expect(cellAreaM2).toBeGreaterThan(2500);
  });
});

describe("computeCutFill", () => {
  it("calculates cut, fill, and net volumes relative to target pad elevation", () => {
    const summary = computeCutFill([102, 104, 98, 100], 100, 100);
    expect(summary).not.toBeNull();
    expect(summary!.cutM3).toBe(600);
    expect(summary!.fillM3).toBe(200);
    expect(summary!.netM3).toBe(400);
    expect(summary!.meanM).toBe(101);
  });
});
