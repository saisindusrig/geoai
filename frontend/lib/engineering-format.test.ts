import { describe, expect, it } from "vitest";
import {
  BENCHMARK_FX_PER_USD,
  convertCurrencyBenchmark,
  describeGradeDefaults,
  formatArea,
  formatEngineeringQty,
  formatLength,
  formatMass,
  formatMoney,
  formatVolume,
  fxDisclosureText,
  normalizeCurrency,
  SI_TO_IMPERIAL,
} from "./engineering-format";
import { formatCrINR } from "./format-display";
import { formatCurrency, formatQty } from "./utils";
import { formatBoqAmount } from "./boq-money";

describe("engineering-format", () => {
  it("normalizes currencies safely with INR fallback", () => {
    expect(normalizeCurrency("usd")).toBe("USD");
    expect(normalizeCurrency(" EUR ")).toBe("EUR");
    expect(normalizeCurrency("gbp")).toBe("GBP");
    expect(normalizeCurrency("inr")).toBe("INR");
    expect(normalizeCurrency(undefined)).toBe("INR");
    expect(normalizeCurrency("UNKNOWN")).toBe("INR");
  });

  it("converts currencies using deterministic benchmark FX rates", () => {
    expect(convertCurrencyBenchmark(83, "INR", "USD")).toBeCloseTo(1, 6);
    expect(convertCurrencyBenchmark(100, "USD", "INR")).toBeCloseTo(8300, 6);
    expect(convertCurrencyBenchmark(100, "USD", "EUR")).toBeCloseTo(100 * BENCHMARK_FX_PER_USD.EUR, 6);
    expect(convertCurrencyBenchmark(500, "GBP", "GBP")).toBe(500);
  });

  it("never leaks INR symbols or Cr suffix for USD/EUR/GBP", () => {
    const usd = formatMoney(12_500_000, "USD", { convertFrom: "INR" });
    const eur = formatMoney(12_500_000, "EUR", { convertFrom: "INR" });
    const gbp = formatMoney(12_500_000, "GBP", { convertFrom: "INR" });
    const inr = formatMoney(12_500_000, "INR");

    expect(usd).toContain("$");
    expect(usd).not.toContain("₹");
    expect(usd).not.toContain("Cr");
    expect(eur).toContain("€");
    expect(eur).not.toContain("₹");
    expect(eur).not.toContain("Cr");
    expect(gbp).toContain("£");
    expect(gbp).not.toContain("₹");
    expect(gbp).not.toContain("Cr");
    expect(inr).toBe("₹1.25 Cr");

    expect(formatCrINR(2_500_000, "USD")).not.toContain("₹");
    expect(formatCrINR(2_500_000, "USD")).toContain("$");
    expect(formatCurrency(2_500_000, "EUR")).not.toContain("Cr");
    expect(formatCurrency(2_500_000, "EUR")).toContain("€");
  });

  it("formats BOQ amounts with per-currency grouping", () => {
    expect(formatBoqAmount(1234567.5, "INR")).toBe("12,34,567.50");
    expect(formatBoqAmount(1234567.5, "USD")).toBe("1,234,567.50");
    expect(formatBoqAmount(1234567.5, "GBP")).toBe("1,234,567.50");
  });

  it("emits clear FX disclosure only when converting across currencies", () => {
    expect(fxDisclosureText("INR", "INR")).toBeNull();
    expect(fxDisclosureText("INR", "USD")).toContain("Converted from INR");
    expect(fxDisclosureText("USD", "INR")).toContain("83.0");
  });

  it("applies exact NIST SI-to-Imperial conversion factors", () => {
    expect(formatLength(10, "metric", 2)).toBe("10.00 m");
    expect(formatLength(10, "imperial", 2)).toBe(`${(10 * SI_TO_IMPERIAL.M_TO_FT).toFixed(2)} ft`);
    expect(formatArea(100, "imperial", 1)).toBe("1,076.4 ft²");
    expect(formatVolume(12.5, "imperial", 2)).toBe("16.35 yd³");
    expect(formatMass(100, "imperial", 1)).toBe("220.5 lb");
    expect(formatEngineeringQty(25.4, "mm", "imperial")).toBe("1.00 in");
    expect(formatEngineeringQty(12.5, "m³", "imperial")).toBe("16.3 yd³");
    expect(formatQty(10, "m", "imperial")).toBe("32.81 ft");
  });

  it("describes concrete and steel grade SI equivalents per design code", () => {
    const isDesc = describeGradeDefaults("IS_456", "M25", "Fe500");
    expect(isDesc.codeLabel).toContain("IS 456:2000");
    expect(isDesc.concreteLabel).toContain("fck = 25 MPa");
    expect(isDesc.steelLabel).toContain("fy = 500 MPa");

    const aciDesc = describeGradeDefaults("ACI_318", "M30", "Fe550");
    expect(aciDesc.codeLabel).toContain("ACI 318-19");
    expect(aciDesc.concreteLabel).toContain("4,350 psi");
    expect(aciDesc.steelLabel).toContain("Grade 80");

    const ecDesc = describeGradeDefaults("EUROCODE", "M25", "Fe500");
    expect(ecDesc.codeLabel).toContain("EN 1992-1-1");
    expect(ecDesc.concreteLabel).toContain("C20/25");
    expect(ecDesc.steelLabel).toContain("B500B");
  });

  it("returns Unknown for null, undefined, or non-finite monetary values", () => {
    expect(formatMoney(null, "INR")).toBe("Unknown");
    expect(formatMoney(undefined, "USD")).toBe("Unknown");
    expect(formatMoney(Number.NaN, "EUR")).toBe("Unknown");
    expect(formatMoney(Number.POSITIVE_INFINITY, "GBP")).toBe("Unknown");
    expect(formatMoney(null, "INR", { unknownLabel: "Unknown (rate missing)" })).toBe(
      "Unknown (rate missing)",
    );
  });
});
