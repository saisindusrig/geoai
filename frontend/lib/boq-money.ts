// BOQ money uses two decimal places with half-up rounding, as on the server.
const minorUnitsPerUnit = BigInt(100);
const two = BigInt(2);

function decimalParts(value: number | null | undefined): [bigint, number] | null {
  if (value == null || typeof value !== "number" || !Number.isFinite(value)) return null;
  const raw = String(value);
  if (!/^-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?$/.test(raw)) return null;
  const [coefficient, exponent = "0"] = raw.split(/[eE]/);
  const [whole, decimal = ""] = coefficient.split(".");
  return [BigInt(whole + decimal), decimal.length - Number(exponent)];
}

function powerOfTen(exponent: number) {
  return BigInt("1" + "0".repeat(exponent));
}

export function lineMinorUnits(quantity: number | null | undefined, rate: number | null | undefined = 1): bigint | null {
  const qParts = decimalParts(quantity);
  const rParts = decimalParts(rate);
  if (!qParts || !rParts) return null;
  const [quantityDigits, quantityScale] = qParts;
  const [rateDigits, rateScale] = rParts;
  const digits = quantityDigits * rateDigits;
  const scale = quantityScale + rateScale - 2;
  if (scale <= 0) return digits * powerOfTen(-scale);
  const divisor = powerOfTen(scale);
  const magnitude = digits < BigInt(0) ? -digits : digits;
  const rounded = (magnitude + divisor / two) / divisor;
  return digits < BigInt(0) ? -rounded : rounded;
}

export function percentMinorUnits(amount: bigint | null | undefined, percent: number | null | undefined): bigint | null {
  if (amount == null) return null;
  const pParts = decimalParts(percent);
  if (!pParts) return null;
  const [digits, scale] = pParts;
  const numerator = amount * digits;
  const percentScale = scale + 2;
  if (percentScale <= 0) return numerator * powerOfTen(-percentScale);
  const denominator = powerOfTen(percentScale);
  const magnitude = numerator < BigInt(0) ? -numerator : numerator;
  const rounded = (magnitude + denominator / two) / denominator;
  return numerator < BigInt(0) ? -rounded : rounded;
}

export function fromMinorUnits(value: bigint | null | undefined): number | null {
  if (value == null) return null;
  return Number(value) / Number(minorUnitsPerUnit);
}

const formatters = new Map<string, Intl.NumberFormat>();

function getAmountFormatter(currency?: string) {
  const code = String(currency || "INR").toUpperCase();
  const locale = code === "INR" ? "en-IN" : code === "EUR" ? "en-IE" : code === "GBP" ? "en-GB" : "en-US";
  let fmt = formatters.get(locale);
  if (!fmt) {
    fmt = new Intl.NumberFormat(locale, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    formatters.set(locale, fmt);
  }
  return fmt;
}

export function formatBoqAmount(amount: number | null | undefined, currency = "INR", unknownLabel = "Unknown") {
  if (amount == null || typeof amount !== "number" || !Number.isFinite(amount)) return unknownLabel;
  return getAmountFormatter(currency).format(amount);
}
