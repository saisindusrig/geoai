/** Routes that keep the light design regardless of device appearance. */
export const MARKETING_LIGHT_PATHS = new Set([
  "/",
  "/about",
  "/changelog",
  "/contact",
  "/formats",
  "/help-center",
  "/login",
  "/privacy",
  "/security",
  "/terms",
  "/walkthrough",
]);

export function normalizeThemePathname(pathname: string | null | undefined): string {
  if (!pathname) return "/";
  const trimmed = pathname.trim();
  if (!trimmed || trimmed === "/") return "/";
  return trimmed.endsWith("/") ? trimmed.slice(0, -1) : trimmed;
}

export function isMarketingThemePath(pathname: string | null | undefined): boolean {
  return MARKETING_LIGHT_PATHS.has(normalizeThemePathname(pathname));
}
