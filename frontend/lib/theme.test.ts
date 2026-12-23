import { describe, expect, it } from "vitest";
import { isMarketingThemePath, normalizeThemePathname } from "./theme";

describe("theme route boundaries", () => {
  it("normalizes trailing slashes and empty paths", () => {
    expect(normalizeThemePathname("/")).toBe("/");
    expect(normalizeThemePathname("/about/")).toBe("/about");
    expect(normalizeThemePathname("")).toBe("/");
    expect(normalizeThemePathname(null)).toBe("/");
  });

  it("keeps public website and login routes on the light design", () => {
    expect(isMarketingThemePath("/")).toBe(true);
    expect(isMarketingThemePath("/about")).toBe(true);
    expect(isMarketingThemePath("/about/")).toBe(true);
    expect(isMarketingThemePath("/help-center")).toBe(true);
    expect(isMarketingThemePath("/help-center/")).toBe(true);
    expect(isMarketingThemePath("/privacy")).toBe(true);
    expect(isMarketingThemePath("/privacy/")).toBe(true);
    expect(isMarketingThemePath("/walkthrough")).toBe(true);
    expect(isMarketingThemePath("/walkthrough/")).toBe(true);
    for (const route of ["/terms", "/security", "/contact", "/formats", "/changelog"]) {
      expect(isMarketingThemePath(route)).toBe(true);
      expect(isMarketingThemePath(`${route}/`)).toBe(true);
    }
    expect(isMarketingThemePath("/login")).toBe(true);
    expect(isMarketingThemePath("/login/")).toBe(true);
  });

  it("lets app and in-app help routes follow the device theme", () => {
    for (const route of [
      "/help",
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
