import { describe, expect, it } from "vitest";
import { isMarketingThemePath, normalizeThemePathname } from "./theme";

describe("theme route boundaries", () => {
  it("normalizes trailing slashes and empty paths", () => {
    expect(normalizeThemePathname("/")).toBe("/");
    expect(normalizeThemePathname("/about/")).toBe("/about");
    expect(normalizeThemePathname("")).toBe("/");
    expect(normalizeThemePathname(null)).toBe("/");
  });

  it("keeps home, about, and login on the light design", () => {
    expect(isMarketingThemePath("/")).toBe(true);
    expect(isMarketingThemePath("/about")).toBe(true);
    expect(isMarketingThemePath("/about/")).toBe(true);
    expect(isMarketingThemePath("/login")).toBe(true);
    expect(isMarketingThemePath("/login/")).toBe(true);
  });

  it("lets app, help, and privacy routes follow the device theme", () => {
    for (const route of [
      "/help",
      "/privacy",
      "/dashboard",
      "/settings",
      "/admin",
      "/projects/42/workspace",
      "/projects/42/analysis",
    ]) {
      expect(isMarketingThemePath(route)).toBe(false);
    }
  });
});
