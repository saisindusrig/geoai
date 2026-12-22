// BOQ money uses two decimal places with half-up rounding, as on the server.
const minorUnitsPerUnit = BigInt(100);
const two = BigInt(2);

function decimalParts(value: number): [bigint, number] {
  const [coefficient, exponent = "0"] = String(value).split("e");
  const [whole, decimal = ""] = coefficient.split(".");
  return [BigInt(whole + decimal), decimal.length - Number(exponent)];
}

function powerOfTen(exponent: number) {
  return BigInt("1" + "0".repeat(exponent));
}

export function lineMinorUnits(quantity: number, rate = 1) {
  const [quantityDigits, quantityScale] = decimalParts(quantity);
  const [rateDigits, rateScale] = decimalParts(rate);
  const digits = quantityDigits * rateDigits;
  const scale = quantityScale + rateScale - 2;
  if (scale <= 0) return digits * powerOfTen(-scale);
  const divisor = powerOfTen(scale);
  const magnitude = digits < BigInt(0) ? -digits : digits;
  const rounded = (magnitude + divisor / two) / divisor;
  return digits < BigInt(0) ? -rounded : rounded;
}

export function percentMinorUnits(amount: bigint, percent: number) {
  const [digits, scale] = decimalParts(percent);
  const numerator = amount * digits;
  const percentScale = scale + 2;
  if (percentScale <= 0) return numerator * powerOfTen(-percentScale);
  const denominator = powerOfTen(percentScale);
  const magnitude = numerator < BigInt(0) ? -numerator : numerator;
  const rounded = (magnitude + denominator / two) / denominator;
  return numerator < BigInt(0) ? -rounded : rounded;
}

export function fromMinorUnits(value: bigint) {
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

export function formatBoqAmount(amount: number, currency = "INR") {
  return getAmountFormatter(currency).format(amount);
}
