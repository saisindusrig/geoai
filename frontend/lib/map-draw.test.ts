import { describe, expect, it } from "vitest";
import { sampleAlignmentPen } from "./map-draw";

describe("alignment pen", () => {
  it("keeps clicked corners exact and samples the dragged anchor's two sides", () => {
    const anchors: [number, number][] = [[0, 0], [1, 0], [2, 0], [3, 0]];
    expect(sampleAlignmentPen(anchors, new Map())).toEqual(anchors);

    const sampled = sampleAlignmentPen(anchors, new Map([[anchors[1], [.2, .5]]]));
    expect(sampled).toHaveLength(50);
    expect(sampled[12][1]).toBeLessThan(0);
    expect(sampled[24]).toEqual(anchors[1]);
    expect(sampled[36][1]).toBeGreaterThan(0);
    expect(sampled.slice(-2)).toEqual(anchors.slice(-2));
  });

  it("keeps curves that cross the antimeridian close to their anchors", () => {
    const anchors: [number, number][] = [[179, 0], [-179, 0]];
    const sampled = sampleAlignmentPen(anchors, new Map([[anchors[0], [.5, .25]]]));
    expect(sampled.every(([lng]) => Math.abs(lng) >= 179 && Math.abs(lng) <= 180)).toBe(true);
  });
});
