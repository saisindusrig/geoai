// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  DEFAULT_BILLING_PROFILE,
  DEFAULT_USER_PREFERENCES,
  normalizeUserPreferences,
  readBillingProfile,
  readUserPreferences,
  USER_PREFS_UPDATED_EVENT,
  BILLING_PROFILE_UPDATED_EVENT,
  writeBillingProfile,
  writeUserPreferences,
} from "./user-preferences";

describe("user-preferences", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("normalizes invalid or missing values back to safe defaults", () => {
    expect(normalizeUserPreferences(null)).toEqual(DEFAULT_USER_PREFERENCES);
    expect(
      normalizeUserPreferences({
        units: "weird" as never,
        currency: "JPY" as never,
        codeStandard: "BS_8110" as never,
        contingencyPct: 99 as never,
        concreteGrade: "M99" as never,
        steelGrade: "Fe999" as never,
        graphicsQuality: "low" as never,
        assistantDetail: "verbose" as never,
        language: "fr" as never,
        showDualUnits: "yes" as never,
        bilingualDrawingLabels: 1 as never,
      }),
    ).toEqual({
      ...DEFAULT_USER_PREFERENCES,
      graphicsQuality: "performance",
    });
  });

  it("preserves valid multilingual and dual-unit preference fields", () => {
    const next = normalizeUserPreferences({
      language: "te",
      showDualUnits: false,
      bilingualDrawingLabels: true,
    });
    expect(next.language).toBe("te");
    expect(next.showDualUnits).toBe(false);
    expect(next.bilingualDrawingLabels).toBe(true);
  });

  it("persists preferences to localStorage and broadcasts custom update events", () => {
    const listener = vi.fn();
    window.addEventListener(USER_PREFS_UPDATED_EVENT, listener);
    try {
      const next = {
        ...DEFAULT_USER_PREFERENCES,
        units: "imperial" as const,
        currency: "USD" as const,
        contingencyPct: 15 as const,
        codeStandard: "ACI_318" as const,
      };
      writeUserPreferences(next);
      expect(readUserPreferences()).toEqual(next);
      expect(listener).toHaveBeenCalledTimes(1);
      expect((listener.mock.calls[0][0] as CustomEvent).detail).toEqual(next);
    } finally {
      window.removeEventListener(USER_PREFS_UPDATED_EVENT, listener);
    }
  });

  it("persists billing profile to localStorage and broadcasts updates", () => {
    const listener = vi.fn();
    window.addEventListener(BILLING_PROFILE_UPDATED_EVENT, listener);
    try {
      expect(readBillingProfile()).toEqual(DEFAULT_BILLING_PROFILE);
      const profile = {
        displayName: "Engineer",
        companyName: "Apex Civil Consultants",
        taxId: "29ABCDE1234F1Z5",
      };
      writeBillingProfile(profile);
      expect(readBillingProfile()).toEqual(profile);
      expect(listener).toHaveBeenCalledTimes(1);
      expect((listener.mock.calls[0][0] as CustomEvent).detail).toEqual(profile);
    } finally {
      window.removeEventListener(BILLING_PROFILE_UPDATED_EVENT, listener);
    }
  });
});
