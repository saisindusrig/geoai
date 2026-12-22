import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";
import { formatEngineeringQty, formatMoney } from "@/lib/engineering-format";
import type { UnitSystem } from "@/lib/user-preferences";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function formatCurrency(n: number, currency = "INR", options?: { convertFrom?: string | null; compact?: boolean }) {
  return formatMoney(n, currency, { compact: options?.compact ?? true, convertFrom: options?.convertFrom });
}

export function formatQty(n: number, unit: string, units: UnitSystem = "metric") {
  if (units === "imperial") {
    return formatEngineeringQty(n, unit, "imperial");
  }
  return `${n.toLocaleString(undefined, { maximumFractionDigits: 1 })} ${unit}`;
}
