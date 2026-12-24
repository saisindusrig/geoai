import { describe, expect, it } from "vitest";
import {
  formatBoqAmount,
  fromMinorUnits,
  lineMinorUnits,
  percentMinorUnits,
} from "./boq-money";

describe("boq-money null-safety", () => {
  it("guards null, undefined, and non-finite numbers without BigInt crashes", () => {
    expect(lineMinorUnits(null, 10)).toBeNull();
    expect(lineMinorUnits(10, null)).toBeNull();
    expect(lineMinorUnits(undefined, undefined)).toBeNull();
    expect(lineMinorUnits(Number.NaN, 10)).toBeNull();
    expect(lineMinorUnits(10, Number.POSITIVE_INFINITY)).toBeNull();
    expect(lineMinorUnits(10, Number.NEGATIVE_INFINITY)).toBeNull();

    expect(percentMinorUnits(null, 10)).toBeNull();
    expect(percentMinorUnits(BigInt(1000), null)).toBeNull();
    expect(percentMinorUnits(BigInt(1000), Number.NaN)).toBeNull();

    expect(fromMinorUnits(null)).toBeNull();
    expect(fromMinorUnits(undefined)).toBeNull();

    expect(formatBoqAmount(null, "INR")).toBe("Unknown");
    expect(formatBoqAmount(undefined, "USD")).toBe("Unknown");
    expect(formatBoqAmount(Number.NaN, "INR", "Unknown (rate missing)")).toBe(
      "Unknown (rate missing)",
    );
  });

  it("preserves exact half-up minor unit arithmetic for valid numbers", () => {
    const minor = lineMinorUnits(1, 1.005);
    expect(minor).toBe(BigInt(101));
    expect(fromMinorUnits(minor)).toBe(1.01);
    expect(percentMinorUnits(BigInt(101), 10)).toBe(BigInt(10));
    expect(formatBoqAmount(1234.5, "USD")).toBe("1,234.50");
  });
});
