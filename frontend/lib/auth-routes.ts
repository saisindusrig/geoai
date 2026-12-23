import { authRequired, getAuthToken } from "@/lib/api";
import { firebaseSignedIn } from "@/lib/firebase-auth";

/** Accept only same-origin absolute paths after authentication. */
export function safeAuthReturnPath(value: string | null): string {
  if (!value || !value.startsWith("/") || value.startsWith("//") || /[\\\u0000-\u0020\u007f]/.test(value)) return "/dashboard";
  return value;
}

/** Login URL with optional post-auth redirect target. */
export function loginPath(next = "/dashboard"): string {
  return `/login?next=${encodeURIComponent(next)}`;
}

/** Account creation URL with a return route for gated AI actions. */
export function registrationPath(next = "/dashboard"): string {
  return `/login?mode=register&next=${encodeURIComponent(next)}`;
}

/**
 * Demo visitors can explore and edit locally. Cloud AI usage requires an
 * account, then returns them to the exact demo state they were viewing.
 */
export function redirectDemoGuestToRegistration(next: string): boolean {
  if (typeof window === "undefined" || getAuthToken()) return false;
  window.location.assign(registrationPath(next));
  return true;
}

/** Entry path for protected app areas — login when JWT is required and user is signed out. */
export function appEntryPath(next = "/dashboard"): string {
  if (typeof window !== "undefined" && (Boolean(getAuthToken()) || firebaseSignedIn())) {
    return next;
  }
  return authRequired() ? loginPath(next) : next;
}

export const PUBLIC_APP_PATHS = new Set([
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
