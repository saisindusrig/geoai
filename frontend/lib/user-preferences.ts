"use client";

import { useCallback, useEffect, useState } from "react";

export type UnitSystem = "metric" | "imperial";
export type CurrencyCode = "INR" | "USD" | "EUR" | "GBP";
export type CodeStandard = "IS_456" | "ACI_318" | "EUROCODE";
export type GraphicsQuality = "auto" | "high" | "balanced" | "performance";
export type ContingencyPct = 5 | 10 | 15;
export type AssistantDetail = "concise" | "detailed";
export type ConcreteGrade = "M20" | "M25" | "M30" | "M35";
export type SteelGrade = "Fe415" | "Fe500" | "Fe550";

export type UserPreferences = {
  units: UnitSystem;
  currency: CurrencyCode;
  codeStandard: CodeStandard;
  contingencyPct: ContingencyPct;
  concreteGrade: ConcreteGrade;
  steelGrade: SteelGrade;
  graphicsQuality: GraphicsQuality;
  showMapLabels: boolean;
  autoSnapTerrain: boolean;
  showGridHelper: boolean;
  enableLocalWorkers: boolean;
  enableLocalAssetCache: boolean;
  assistantDetail: AssistantDetail;
};

export type UserBillingProfile = {
  displayName: string;
  companyName: string;
  taxId: string;
};

const PREFS_KEY = "struvocivil:user-prefs:v1";
const PROFILE_KEY = "struvocivil:billing-profile:v1";

export const DEFAULT_USER_PREFERENCES: UserPreferences = {
  units: "metric",
  currency: "INR",
  codeStandard: "IS_456",
  contingencyPct: 10,
  concreteGrade: "M25",
  steelGrade: "Fe500",
  graphicsQuality: "auto",
  showMapLabels: true,
  autoSnapTerrain: true,
  showGridHelper: true,
  enableLocalWorkers: true,
  enableLocalAssetCache: true,
  assistantDetail: "concise",
};

export const DEFAULT_BILLING_PROFILE: UserBillingProfile = {
  displayName: "",
  companyName: "",
  taxId: "",
};

function safeReadJson<T extends Record<string, unknown>>(key: string, fallback: T): T {
  if (typeof window === "undefined") return fallback;
  try {
    const raw = window.localStorage.getItem(key);
    if (!raw) return fallback;
    const parsed = JSON.parse(raw) as Partial<T>;
    if (!parsed || typeof parsed !== "object") return fallback;
    return { ...fallback, ...parsed };
  } catch {
    return fallback;
  }
}

function normalizeGraphicsQuality(value: unknown): GraphicsQuality {
  if (value === "high" || value === "balanced" || value === "performance") return value;
  if (value === "low") return "performance";
  return "auto";
}

export function readUserPreferences(): UserPreferences {
  const raw = safeReadJson<UserPreferences>(PREFS_KEY, DEFAULT_USER_PREFERENCES);
  return {
    units: raw.units === "imperial" ? "imperial" : "metric",
    currency: raw.currency === "USD" || raw.currency === "EUR" || raw.currency === "GBP" ? raw.currency : "INR",
    codeStandard: raw.codeStandard === "ACI_318" || raw.codeStandard === "EUROCODE" ? raw.codeStandard : "IS_456",
    contingencyPct: raw.contingencyPct === 5 || raw.contingencyPct === 15 ? raw.contingencyPct : 10,
    concreteGrade: raw.concreteGrade === "M20" || raw.concreteGrade === "M30" || raw.concreteGrade === "M35" ? raw.concreteGrade : "M25",
    steelGrade: raw.steelGrade === "Fe415" || raw.steelGrade === "Fe550" ? raw.steelGrade : "Fe500",
    graphicsQuality: normalizeGraphicsQuality(raw.graphicsQuality),
    showMapLabels: typeof raw.showMapLabels === "boolean" ? raw.showMapLabels : true,
    autoSnapTerrain: typeof raw.autoSnapTerrain === "boolean" ? raw.autoSnapTerrain : true,
    showGridHelper: typeof raw.showGridHelper === "boolean" ? raw.showGridHelper : true,
    enableLocalWorkers: typeof raw.enableLocalWorkers === "boolean" ? raw.enableLocalWorkers : true,
    enableLocalAssetCache: typeof raw.enableLocalAssetCache === "boolean" ? raw.enableLocalAssetCache : true,
    assistantDetail: raw.assistantDetail === "detailed" ? "detailed" : "concise",
  };
}

export const USER_PREFS_UPDATED_EVENT = "struvocivil:user-prefs-updated";

export function writeUserPreferences(next: UserPreferences): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(PREFS_KEY, JSON.stringify(next));
    window.dispatchEvent(new CustomEvent(USER_PREFS_UPDATED_EVENT, { detail: next }));
  } catch {
    // Ignore storage quota errors in private browsing
  }
}

export function readBillingProfile(): UserBillingProfile {
  const raw = safeReadJson<UserBillingProfile>(PROFILE_KEY, DEFAULT_BILLING_PROFILE);
  return {
    displayName: typeof raw.displayName === "string" ? raw.displayName : "",
    companyName: typeof raw.companyName === "string" ? raw.companyName : "",
    taxId: typeof raw.taxId === "string" ? raw.taxId : "",
  };
}

export function writeBillingProfile(next: UserBillingProfile): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(PROFILE_KEY, JSON.stringify(next));
  } catch {
    // Ignore storage quota errors
  }
}

export function useUserPreferences() {
  const [preferences, setPreferences] = useState<UserPreferences>(DEFAULT_USER_PREFERENCES);
  const [hydrated, setHydrated] = useState(false);

  useEffect(() => {
    setPreferences(readUserPreferences());
    setHydrated(true);
  }, []);

  const updatePreferences = useCallback((patch: Partial<UserPreferences>) => {
    setPreferences((current) => {
      const next = { ...current, ...patch };
      writeUserPreferences(next);
      return next;
    });
  }, []);

  return { preferences, updatePreferences, hydrated };
}
