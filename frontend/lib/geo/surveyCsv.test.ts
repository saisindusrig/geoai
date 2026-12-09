import { describe, expect, it } from "vitest";
import { parseSurveyCsv } from "./surveyCsv";

describe("parseSurveyCsv", () => {
  it("parses CSV rows with headers", () => {
    const csv = "id,lat,lng,z\nBM-1,12.9716,77.5946,920.4\nBM-2,12.9720,77.5950,922.1";
    const pts = parseSurveyCsv(csv);
    expect(pts).toEqual([
      { id: "BM-1", lat: 12.9716, lng: 77.5946, elevationM: 920.4 },
      { id: "BM-2", lat: 12.972, lng: 77.595, elevationM: 922.1 },
    ]);
  });

  it("parses headerless lat,lng,z rows and assigns default benchmark IDs", () => {
    const csv = "12.9716,77.5946,915\n12.972,77.595";
    const pts = parseSurveyCsv(csv);
    expect(pts).toEqual([
      { id: "BM-1", lat: 12.9716, lng: 77.5946, elevationM: 915 },
      { id: "BM-2", lat: 12.972, lng: 77.595, elevationM: null },
    ]);
  });
});
