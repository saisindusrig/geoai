// @vitest-environment jsdom
import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import {
  DEFAULT_USER_PREFERENCES,
  readUserPreferences,
  useUserPreferences,
} from "./user-preferences";

afterEach(() => {
  window.localStorage.clear();
  cleanup();
});

describe("user-preferences", () => {
  it("returns defaults when storage is empty or invalid", () => {
    expect(readUserPreferences()).toEqual(DEFAULT_USER_PREFERENCES);
    window.localStorage.setItem("struvocivil:user-prefs:v1", "{bad-json");
    expect(readUserPreferences()).toEqual(DEFAULT_USER_PREFERENCES);
  });

  it("persists updates to localStorage and migrates legacy low quality", () => {
    const { result } = renderHook(() => useUserPreferences());
    act(() => {
      result.current.updatePreferences({
        units: "imperial",
        currency: "USD",
        graphicsQuality: "performance",
        showMapLabels: false,
        enableLocalWorkers: false,
      });
    });

    expect(result.current.preferences).toMatchObject({
      units: "imperial",
      currency: "USD",
      graphicsQuality: "performance",
      showMapLabels: false,
      enableLocalWorkers: false,
    });
    expect(readUserPreferences()).toMatchObject({
      units: "imperial",
      currency: "USD",
      graphicsQuality: "performance",
      showMapLabels: false,
      enableLocalWorkers: false,
    });

    window.localStorage.setItem(
      "struvocivil:user-prefs:v1",
      JSON.stringify({ graphicsQuality: "low" }),
    );
    expect(readUserPreferences().graphicsQuality).toBe("performance");
  });
});
