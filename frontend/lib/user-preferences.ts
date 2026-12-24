"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api, authRequired, getAuthToken } from "@/lib/api";

export type UnitSystem = "metric" | "imperial";
export type CurrencyCode = "INR" | "USD" | "EUR" | "GBP";
export type CodeStandard = "IS_456" | "ACI_318" | "EUROCODE";
export type GraphicsQuality = "auto" | "high" | "balanced" | "performance";
export type ContingencyPct = 5 | 10 | 15;
export type AssistantDetail = "concise" | "detailed";
export type ConcreteGrade = "M20" | "M25" | "M30" | "M35";
export type SteelGrade = "Fe415" | "Fe500" | "Fe550";
export type UserLanguage = "en" | "hi" | "te" | "ta" | "kn" | "ml" | "mr" | "gu" | "bn" | "pa";
export type PreferencesSyncState = "idle" | "saving" | "synced" | "local_only" | "error";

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
  language: UserLanguage;
  showDualUnits: boolean;
  bilingualDrawingLabels: boolean;
};

export type UserBillingProfile = {
  displayName: string;
  companyName: string;
  taxId: string;
};

type ServerPreferencesResponse = {
  preferences: UserPreferences;
  billing_profile: UserBillingProfile;
  source: "server" | "default";
};

const PREFS_KEY = "struvocivil:user-prefs:v1";
const PROFILE_KEY = "struvocivil:billing-profile:v1";
const PROJECT_PREFS_KEY_PREFIX = "struvocivil:project-prefs:v1:";

export type ProjectEngineeringOverrides = Partial<
  Pick<
    UserPreferences,
    "units" | "currency" | "codeStandard" | "contingencyPct" | "concreteGrade" | "steelGrade"
  >
>;

export function writeProjectEngineeringOverrides(
  projectId: number,
  overrides: ProjectEngineeringOverrides,
): void {
  if (typeof window === "undefined" || !Number.isSafeInteger(projectId) || projectId <= 0) return;
  try {
    const clean: ProjectEngineeringOverrides = {};
    if (overrides.units === "metric" || overrides.units === "imperial") clean.units = overrides.units;
    if (overrides.currency === "INR" || overrides.currency === "USD" || overrides.currency === "EUR" || overrides.currency === "GBP") {
      clean.currency = overrides.currency;
    }
    if (overrides.codeStandard === "IS_456" || overrides.codeStandard === "ACI_318" || overrides.codeStandard === "EUROCODE") {
      clean.codeStandard = overrides.codeStandard;
    }
    if (overrides.contingencyPct === 5 || overrides.contingencyPct === 10 || overrides.contingencyPct === 15) {
      clean.contingencyPct = overrides.contingencyPct;
    }
    if (overrides.concreteGrade === "M20" || overrides.concreteGrade === "M25" || overrides.concreteGrade === "M30" || overrides.concreteGrade === "M35") {
      clean.concreteGrade = overrides.concreteGrade;
    }
    if (overrides.steelGrade === "Fe415" || overrides.steelGrade === "Fe500" || overrides.steelGrade === "Fe550") {
      clean.steelGrade = overrides.steelGrade;
    }
    if (Object.keys(clean).length === 0) {
      window.localStorage.removeItem(`${PROJECT_PREFS_KEY_PREFIX}${projectId}`);
      return;
    }
    window.localStorage.setItem(`${PROJECT_PREFS_KEY_PREFIX}${projectId}`, JSON.stringify(clean));
  } catch {
    // Ignore storage quota errors in private browsing
  }
}

export function resolveProjectPreferences(
  projectId: number | null | undefined,
  fallback: UserPreferences,
): UserPreferences {
  if (typeof window === "undefined" || !projectId || !Number.isSafeInteger(projectId) || projectId <= 0) {
    return fallback;
  }
  const overrides = safeReadJson<ProjectEngineeringOverrides>(
    `${PROJECT_PREFS_KEY_PREFIX}${projectId}`,
    {},
  );
  if (Object.keys(overrides).length === 0) return fallback;
  return normalizeUserPreferences({ ...fallback, ...overrides });
}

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
  language: "en",
  showDualUnits: true,
  bilingualDrawingLabels: false,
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

const VALID_LANGUAGES = new Set<UserLanguage>(["en", "hi", "te", "ta", "kn", "ml", "mr", "gu", "bn", "pa"]);

export function normalizeUserPreferences(raw: Partial<UserPreferences> | null | undefined): UserPreferences {
  const src = raw && typeof raw === "object" ? raw : {};
  const rawLang = typeof src.language === "string" ? (src.language as UserLanguage) : "en";
  return {
    units: src.units === "imperial" ? "imperial" : "metric",
    currency: src.currency === "USD" || src.currency === "EUR" || src.currency === "GBP" ? src.currency : "INR",
    codeStandard: src.codeStandard === "ACI_318" || src.codeStandard === "EUROCODE" ? src.codeStandard : "IS_456",
    contingencyPct: src.contingencyPct === 5 || src.contingencyPct === 15 ? src.contingencyPct : 10,
    concreteGrade: src.concreteGrade === "M20" || src.concreteGrade === "M30" || src.concreteGrade === "M35" ? src.concreteGrade : "M25",
    steelGrade: src.steelGrade === "Fe415" || src.steelGrade === "Fe550" ? src.steelGrade : "Fe500",
    graphicsQuality: normalizeGraphicsQuality(src.graphicsQuality),
    showMapLabels: typeof src.showMapLabels === "boolean" ? src.showMapLabels : true,
    autoSnapTerrain: typeof src.autoSnapTerrain === "boolean" ? src.autoSnapTerrain : true,
    showGridHelper: typeof src.showGridHelper === "boolean" ? src.showGridHelper : true,
    enableLocalWorkers: typeof src.enableLocalWorkers === "boolean" ? src.enableLocalWorkers : true,
    enableLocalAssetCache: typeof src.enableLocalAssetCache === "boolean" ? src.enableLocalAssetCache : true,
    assistantDetail: src.assistantDetail === "detailed" ? "detailed" : "concise",
    language: VALID_LANGUAGES.has(rawLang) ? rawLang : "en",
    showDualUnits: typeof src.showDualUnits === "boolean" ? src.showDualUnits : true,
    bilingualDrawingLabels: typeof src.bilingualDrawingLabels === "boolean" ? src.bilingualDrawingLabels : false,
  };
}

export function readUserPreferences(): UserPreferences {
  const raw = safeReadJson<UserPreferences>(PREFS_KEY, DEFAULT_USER_PREFERENCES);
  return normalizeUserPreferences(raw);
}

export const USER_PREFS_UPDATED_EVENT = "struvocivil:user-prefs-updated";
export const BILLING_PROFILE_UPDATED_EVENT = "struvocivil:billing-profile-updated";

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
    window.dispatchEvent(new CustomEvent(BILLING_PROFILE_UPDATED_EVENT, { detail: next }));
  } catch {
    // Ignore storage quota errors
  }
}

function canSyncWithServer(): boolean {
  if (typeof window === "undefined") return false;
  return !authRequired() || Boolean(getAuthToken());
}

let serverHydratedPromise: Promise<ServerPreferencesResponse | null> | null = null;

async function fetchServerPreferences(): Promise<ServerPreferencesResponse | null> {
  if (!canSyncWithServer()) return null;
  if (!serverHydratedPromise) {
    serverHydratedPromise = api
      .get<ServerPreferencesResponse>("/api/auth/preferences")
      .then((res) => {
        if (res && res.source === "server") {
          const normalizedPrefs = normalizeUserPreferences(res.preferences);
          writeUserPreferences(normalizedPrefs);
          if (res.billing_profile) {
            writeBillingProfile(res.billing_profile);
          }
        }
        return res;
      })
      .catch(() => null)
      .finally(() => {
        // Allow future fresh page checks if needed while avoiding duplicate bursts.
        window.setTimeout(() => {
          serverHydratedPromise = null;
        }, 5000);
      });
  }
  return serverHydratedPromise;
}

export function useUserPreferences() {
  const [preferences, setPreferences] = useState<UserPreferences>(DEFAULT_USER_PREFERENCES);
  const [hydrated, setHydrated] = useState(false);
  const [syncState, setSyncState] = useState<PreferencesSyncState>("idle");
  const preferencesRef = useRef<UserPreferences>(DEFAULT_USER_PREFERENCES);
  const pendingPatchRef = useRef<Partial<UserPreferences>>({});
  const saveTimerRef = useRef<number | null>(null);

  useEffect(() => {
    const local = readUserPreferences();
    preferencesRef.current = local;
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setPreferences(local);
    setHydrated(true);

    if (canSyncWithServer()) {
      void fetchServerPreferences().then((res) => {
        if (!res) {
          setSyncState("local_only");
          return;
        }
        if (res.source === "server") {
          const normalized = normalizeUserPreferences(res.preferences);
          preferencesRef.current = normalized;
          setPreferences(normalized);
        }
        setSyncState("synced");
      });
    } else {
      setSyncState("local_only");
    }

    const onCustom = (event: Event) => {
      const detail = (event as CustomEvent<UserPreferences>).detail;
      if (detail) {
        const normalized = normalizeUserPreferences(detail);
        preferencesRef.current = normalized;
        setPreferences(normalized);
      }
    };
    const onStorage = (event: StorageEvent) => {
      if (event.key === PREFS_KEY) {
        const next = readUserPreferences();
        preferencesRef.current = next;
        setPreferences(next);
      }
    };

    window.addEventListener(USER_PREFS_UPDATED_EVENT, onCustom);
    window.addEventListener("storage", onStorage);
    return () => {
      window.removeEventListener(USER_PREFS_UPDATED_EVENT, onCustom);
      window.removeEventListener("storage", onStorage);
      if (saveTimerRef.current !== null) {
        window.clearTimeout(saveTimerRef.current);
      }
    };
  }, []);

  const flushServerSave = useCallback(async () => {
    const patch = pendingPatchRef.current;
    pendingPatchRef.current = {};
    if (Object.keys(patch).length === 0) return;
    if (!canSyncWithServer()) {
      setSyncState("local_only");
      return;
    }
    setSyncState("saving");
    try {
      const res = await api.put<ServerPreferencesResponse>("/api/auth/preferences", {
        preferences: patch,
      });
      if (res?.preferences) {
        const normalized = normalizeUserPreferences(res.preferences);
        writeUserPreferences(normalized);
      }
      setSyncState("synced");
    } catch {
      setSyncState("error");
    }
  }, []);

  const updatePreferences = useCallback(
    (patch: Partial<UserPreferences>) => {
      const next = normalizeUserPreferences({ ...preferencesRef.current, ...patch });
      preferencesRef.current = next;
      setPreferences(next);
      writeUserPreferences(next);
      pendingPatchRef.current = { ...pendingPatchRef.current, ...patch };
      if (!canSyncWithServer()) {
        setSyncState("local_only");
        return;
      }
      setSyncState("saving");
      if (saveTimerRef.current !== null) {
        window.clearTimeout(saveTimerRef.current);
      }
      saveTimerRef.current = window.setTimeout(() => {
        saveTimerRef.current = null;
        void flushServerSave();
      }, 250);
    },
    [flushServerSave],
  );

  return { preferences, updatePreferences, hydrated, syncState };
}

export function useBillingProfile() {
  const [profile, setProfile] = useState<UserBillingProfile>(DEFAULT_BILLING_PROFILE);
  const [syncState, setSyncState] = useState<PreferencesSyncState>("idle");

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setProfile(readBillingProfile());
    if (canSyncWithServer()) {
      void fetchServerPreferences().then((res) => {
        if (res?.source === "server" && res.billing_profile) {
          setProfile(res.billing_profile);
        }
        setSyncState(res ? "synced" : "local_only");
      });
    } else {
      setSyncState("local_only");
    }

    const onCustom = (event: Event) => {
      const detail = (event as CustomEvent<UserBillingProfile>).detail;
      if (detail) setProfile(detail);
    };
    const onStorage = (event: StorageEvent) => {
      if (event.key === PROFILE_KEY) setProfile(readBillingProfile());
    };
    window.addEventListener(BILLING_PROFILE_UPDATED_EVENT, onCustom);
    window.addEventListener("storage", onStorage);
    return () => {
      window.removeEventListener(BILLING_PROFILE_UPDATED_EVENT, onCustom);
      window.removeEventListener("storage", onStorage);
    };
  }, []);

  const saveProfile = useCallback(async (next: UserBillingProfile) => {
    setProfile(next);
    writeBillingProfile(next);
    if (!canSyncWithServer()) {
      setSyncState("local_only");
      return { synced: false };
    }
    setSyncState("saving");
    try {
      const res = await api.put<ServerPreferencesResponse>("/api/auth/preferences", {
        billing_profile: next,
      });
      if (res?.billing_profile) {
        setProfile(res.billing_profile);
        writeBillingProfile(res.billing_profile);
      }
      setSyncState("synced");
      return { synced: true };
    } catch {
      setSyncState("error");
      return { synced: false };
    }
  }, []);

  return { profile, saveProfile, syncState };
}
