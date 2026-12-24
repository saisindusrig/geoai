import type {
  CodeStandard,
  ConcreteGrade,
  CurrencyCode,
  SteelGrade,
  UnitSystem,
} from "@/lib/user-preferences";

/** Exact NIST conversion factors from canonical internal SI units. */
export const SI_TO_IMPERIAL = {
  M_TO_FT: 3.280839895,
  MM_TO_IN: 0.039370079,
  SQM_TO_SQFT: 10.763910417,
  CUM_TO_CUYD: 1.307950619,
  KG_TO_LB: 2.204622622,
  MPA_TO_PSI: 145.03773773,
} as const;

/**
 * Benchmark FX rates per 1 USD, strictly mirrored from
 * `backend/app/services/calculations/cost.py::JURISDICTION_CURRENCY_PROFILES`.
 */
export const BENCHMARK_FX_PER_USD: Record<CurrencyCode, number> = {
  USD: 1.0,
  INR: 83.0,
  EUR: 0.92,
  GBP: 0.79,
};

export const CURRENCY_META: Record<
  CurrencyCode,
  { symbol: string; locale: string; label: string }
> = {
  INR: { symbol: "₹", locale: "en-IN", label: "INR (₹)" },
  USD: { symbol: "$", locale: "en-US", label: "USD ($)" },
  EUR: { symbol: "€", locale: "en-IE", label: "EUR (€)" },
  GBP: { symbol: "£", locale: "en-GB", label: "GBP (£)" },
};

export const CODE_STANDARD_META: Record<
  CodeStandard,
  {
    label: string;
    region: string;
    jurisdiction: "IN" | "US" | "EU";
    suggestedUnits: UnitSystem;
    suggestedCurrency: CurrencyCode;
    concreteCode: string;
    rebarCode: string;
  }
> = {
  IS_456: {
    label: "IS 456 / CPWD",
    region: "India",
    jurisdiction: "IN",
    suggestedUnits: "metric",
    suggestedCurrency: "INR",
    concreteCode: "IS 456:2000",
    rebarCode: "IS 1786 / SP 34",
  },
  ACI_318: {
    label: "ACI 318 / RSMeans",
    region: "US",
    jurisdiction: "US",
    suggestedUnits: "imperial",
    suggestedCurrency: "USD",
    concreteCode: "ACI 318-19",
    rebarCode: "ASTM A615",
  },
  EUROCODE: {
    label: "Eurocode 2",
    region: "EU",
    jurisdiction: "EU",
    suggestedUnits: "metric",
    suggestedCurrency: "EUR",
    concreteCode: "EN 1992-1-1",
    rebarCode: "EN 10080",
  },
};

export const CONCRETE_GRADE_EQUIVALENTS: Record<
  ConcreteGrade,
  { fckMpa: number; eurocode: string; aciPsi: string }
> = {
  M20: { fckMpa: 20, eurocode: "C16/20", aciPsi: "2,900 psi" },
  M25: { fckMpa: 25, eurocode: "C20/25", aciPsi: "3,625 psi" },
  M30: { fckMpa: 30, eurocode: "C25/30", aciPsi: "4,350 psi" },
  M35: { fckMpa: 35, eurocode: "C28/35", aciPsi: "5,075 psi" },
};

export const STEEL_GRADE_EQUIVALENTS: Record<
  SteelGrade,
  { fyMpa: number; eurocode: string; astmGrade: string }
> = {
  Fe415: { fyMpa: 415, eurocode: "B400", astmGrade: "Grade 60" },
  Fe500: { fyMpa: 500, eurocode: "B500B", astmGrade: "Grade 72" },
  Fe550: { fyMpa: 550, eurocode: "B550", astmGrade: "Grade 80" },
};

export function normalizeCurrency(raw?: string | null): CurrencyCode {
  const code = String(raw || "INR").trim().toUpperCase();
  if (code === "USD" || code === "EUR" || code === "GBP") return code;
  return "INR";
}

export function convertCurrencyBenchmark(
  amount: number,
  fromCurrency: CurrencyCode,
  toCurrency: CurrencyCode,
): number {
  if (!Number.isFinite(amount) || fromCurrency === toCurrency) return amount;
  const usd = amount / BENCHMARK_FX_PER_USD[fromCurrency];
  return usd * BENCHMARK_FX_PER_USD[toCurrency];
}

export function formatMoney(
  amount: number | null | undefined,
  currencyInput: string = "INR",
  options?: {
    compact?: boolean;
    decimals?: number;
    convertFrom?: string | null;
    unknownLabel?: string;
  },
): string {
  if (amount == null || !Number.isFinite(amount)) {
    return options?.unknownLabel ?? "Unknown";
  }
  const target = normalizeCurrency(currencyInput);
  const meta = CURRENCY_META[target];
  const source = options?.convertFrom ? normalizeCurrency(options.convertFrom) : target;
  const value = convertCurrencyBenchmark(amount, source, target);

  if (options?.compact !== false) {
    if (target === "INR") {
      if (Math.abs(value) >= 1e7) return `${meta.symbol}${(value / 1e7).toFixed(2)} Cr`;
      if (Math.abs(value) >= 1e5) return `${meta.symbol}${(value / 1e5).toFixed(2)} L`;
    } else {
      if (Math.abs(value) >= 1e9) return `${meta.symbol}${(value / 1e9).toFixed(2)}B`;
      if (Math.abs(value) >= 1e6) return `${meta.symbol}${(value / 1e6).toFixed(2)}M`;
      if (Math.abs(value) >= 1e3) return `${meta.symbol}${(value / 1e3).toFixed(1)}K`;
    }
  }

  const maxDecimals = options?.decimals ?? 0;
  return new Intl.NumberFormat(meta.locale, {
    style: "currency",
    currency: target,
    minimumFractionDigits: maxDecimals,
    maximumFractionDigits: maxDecimals,
  }).format(value);
}

export function fxDisclosureText(fromCurrency: string, toCurrency: string): string | null {
  const from = normalizeCurrency(fromCurrency);
  const to = normalizeCurrency(toCurrency);
  if (from === to) return null;
  const rate = BENCHMARK_FX_PER_USD[to] / BENCHMARK_FX_PER_USD[from];
  return `Converted from ${from} at benchmark FX (1 ${from} ≈ ${rate.toFixed(rate >= 10 ? 1 : 3)} ${to})`;
}

export function formatLength(meters: number, units: UnitSystem, decimals = 2): string {
  if (!Number.isFinite(meters)) return `0 ${units === "imperial" ? "ft" : "m"}`;
  if (units === "imperial") {
    return `${(meters * SI_TO_IMPERIAL.M_TO_FT).toFixed(decimals)} ft`;
  }
  return `${meters.toFixed(decimals)} m`;
}

export function formatArea(sqm: number, units: UnitSystem, decimals = 1): string {
  if (!Number.isFinite(sqm)) return `0 ${units === "imperial" ? "ft²" : "m²"}`;
  if (units === "imperial") {
    return `${(sqm * SI_TO_IMPERIAL.SQM_TO_SQFT).toLocaleString("en-US", {
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals,
    })} ft²`;
  }
  return `${sqm.toLocaleString("en-IN", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  })} m²`;
}

export function formatVolume(cum: number, units: UnitSystem, decimals = 2): string {
  if (!Number.isFinite(cum)) return `0 ${units === "imperial" ? "yd³" : "m³"}`;
  if (units === "imperial") {
    return `${(cum * SI_TO_IMPERIAL.CUM_TO_CUYD).toLocaleString("en-US", {
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals,
    })} yd³`;
  }
  return `${cum.toLocaleString("en-IN", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  })} m³`;
}

export function formatMass(kg: number, units: UnitSystem, decimals = 1): string {
  if (!Number.isFinite(kg)) return `0 ${units === "imperial" ? "lb" : "kg"}`;
  if (units === "imperial") {
    return `${(kg * SI_TO_IMPERIAL.KG_TO_LB).toLocaleString("en-US", {
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals,
    })} lb`;
  }
  return `${kg.toLocaleString("en-IN", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  })} kg`;
}

export function formatEngineeringQty(
  value: number,
  siUnit: string,
  units: UnitSystem,
): string {
  const u = siUnit.trim().toLowerCase();
  if (u === "m3" || u === "m³" || u === "cum") return formatVolume(value, units, 1);
  if (u === "m2" || u === "m²" || u === "sqm") return formatArea(value, units, 1);
  if (u === "m") return formatLength(value, units, 2);
  if (u === "mm") {
    return units === "imperial"
      ? `${(value * SI_TO_IMPERIAL.MM_TO_IN).toFixed(2)} in`
      : `${value.toFixed(0)} mm`;
  }
  if (u === "kg") return formatMass(value, units, 0);
  return `${value.toLocaleString(units === "imperial" ? "en-US" : "en-IN", {
    maximumFractionDigits: 1,
  })} ${siUnit}`;
}

export function describeGradeDefaults(
  codeStandard: CodeStandard,
  concreteGrade: ConcreteGrade,
  steelGrade: SteelGrade,
): {
  codeLabel: string;
  concreteLabel: string;
  steelLabel: string;
} {
  const code = CODE_STANDARD_META[codeStandard];
  const conc = CONCRETE_GRADE_EQUIVALENTS[concreteGrade];
  const steel = STEEL_GRADE_EQUIVALENTS[steelGrade];

  const concreteLabel =
    codeStandard === "ACI_318"
      ? `${concreteGrade} (fck ${conc.fckMpa} MPa · ≈ ${conc.aciPsi})`
      : codeStandard === "EUROCODE"
        ? `${concreteGrade} (fck ${conc.fckMpa} MPa · ≈ ${conc.eurocode})`
        : `${concreteGrade} (fck = ${conc.fckMpa} MPa)`;

  const steelLabel =
    codeStandard === "ACI_318"
      ? `${steelGrade} (fy ${steel.fyMpa} MPa · ≈ ${steel.astmGrade})`
      : codeStandard === "EUROCODE"
        ? `${steelGrade} (fy ${steel.fyMpa} MPa · ≈ ${steel.eurocode})`
        : `${steelGrade} (fy = ${steel.fyMpa} MPa)`;

  return {
    codeLabel: `${code.concreteCode} · ${code.rebarCode}`,
    concreteLabel,
    steelLabel,
  };
}
