"use client";

import Link from "next/link";
import { Fragment, useCallback, useEffect, useRef, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { api, clearAuthToken, getAuthToken } from "@/lib/api";
import { PUBLIC_APP_PATHS, safeAuthReturnPath } from "@/lib/auth-routes";
import { firebaseMode, firebaseSignedIn, freshPreviewMode, isAuthConfiguration, prepareFirebase, sessionRevision, subscribeSession } from "@/lib/firebase-auth";
import { useProjectStore } from "@/stores/projectStore";
import { useToastStore } from "@/lib/toast";

/** Remount account-scoped views and reset the existing store on identity changes. */
export default function SessionBoundary({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const isPublicRoute = pathname !== null && PUBLIC_APP_PATHS.has(pathname);
  const [epoch, setEpoch] = useState(sessionRevision);
  const [state, setState] = useState<"checking" | "ready" | "unavailable">("checking");
  const retriedPath = useRef<string | null>(null);
  const mounted = useRef(true);

  const loadConfig = useCallback(() => {
    void api.get<unknown>("/api/auth/config").then(async config => {
      if (!mounted.current) return;
      if (!isAuthConfiguration(config)) throw new Error("Invalid authentication configuration");
      await prepareFirebase(config);
      if (mounted.current) setState("ready");
    }).catch(() => { if (mounted.current) setState("unavailable"); });
  }, []);

  useEffect(() => {
    mounted.current = true;
    const stop = subscribeSession(() => {
      useProjectStore.setState(useProjectStore.getInitialState(), true);
      useToastStore.setState({ toasts: [] });
      if (firebaseMode()) {
        // Account-specific view caches only; retain original offline sandbox drafts.
        try {
          Object.keys(localStorage).filter(key => /^(geoai-map-bookmarks-|geoai:analysis-guided:|project-\d+-)/.test(key))
            .forEach(key => localStorage.removeItem(key));
        } catch { /* In-memory stores and stale-response guards still clear. */ }
      }
      if (mounted.current) setEpoch(sessionRevision());
    });
    loadConfig();
    return () => { mounted.current = false; stop(); };
  }, [loadConfig]);

  const [failedRedirectKey, setFailedRedirectKey] = useState<string | null>(null);
  const onAuthLanding = pathname === "/" || pathname === "/login";
  const hasLocalSession =
    state === "ready" && onAuthLanding
      ? (firebaseMode() ? firebaseSignedIn() : Boolean(getAuthToken()))
      : false;
  const redirectKey = hasLocalSession ? `${pathname}:${epoch}` : null;
  const redirectingAuthed = Boolean(redirectKey && failedRedirectKey !== redirectKey);

  useEffect(() => {
    if (!redirectKey) return;
    let active = true;
    void api.get("/api/auth/me").then(() => {
      if (!active) return;
      const target = pathname === "/login"
        ? safeAuthReturnPath(new URLSearchParams(window.location.search).get("next"))
        : "/dashboard";
      // A full document reload discards Firebase's default in-memory session.
      if (firebaseMode() || target === "/download/windows") router.replace(target);
      else window.location.replace(target);
    }).catch(() => {
      if (!active) return;
      if (!firebaseMode()) clearAuthToken();
      setFailedRedirectKey(redirectKey);
    });
    return () => { active = false; };
  }, [redirectKey, pathname, router]);

  useEffect(() => {
    if (!isPublicRoute && state === "unavailable" && pathname && retriedPath.current !== pathname) {
      retriedPath.current = pathname;
      loadConfig();
    }
  }, [isPublicRoute, state, pathname, loadConfig]);
  if (redirectingAuthed && (pathname === "/" || pathname === "/login")) {
    return <div className="p-6 text-sm text-muted-foreground" role="status">Opening your workspace…</div>;
  }
  if (state !== "ready" && !isPublicRoute) {
    if (state === "checking") {
      return <div className="p-6 text-sm text-muted-foreground" role="status">Checking authentication configuration…</div>;
    }
    return (
      <div className="flex min-h-[60vh] items-center justify-center p-6" role="status">
        <div className="max-w-md rounded-xl border border-border bg-card p-6 text-sm shadow-sm">
          <p className="font-medium text-foreground">Authentication configuration unavailable. Reload to try again.</p>
          <p className="mt-2 text-muted-foreground">
            The backend authentication service could not be reached. Check that the API server is running, then retry.
          </p>
          <div className="mt-4 flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={() => {
                setState("checking");
                loadConfig();
              }}
              className="rounded-lg bg-primary px-4 py-2 text-sm font-medium text-primary-foreground hover:bg-primary/90"
            >
              Retry
            </button>
            <Link href="/" className="text-sm font-medium text-muted-foreground hover:text-foreground">
              Back to homepage
            </Link>
          </div>
        </div>
      </div>
    );
  }
  if (firebaseMode() && typeof window !== "undefined" && /(?:[?&]local=1)|\/projects\/999999\/workspace/.test(window.location.pathname + window.location.search)) {
    return <div className="p-6 text-sm text-muted-foreground" role="status">Local development workspaces are unavailable in Firebase mode. Open an authorized project from the dashboard.</div>;
  }
  // Preserve the login's pending/error state while the SDK changes identities.
  // Protected account views still remount on every session revision.
  return <Fragment key={pathname === "/login" ? "login" : epoch}>
    {freshPreviewMode() && <div role="status" aria-label="Fresh preview isolation" className="fixed inset-x-0 bottom-0 z-[100] border-t border-primary/30 bg-background px-4 py-2 text-center text-sm">Fresh local preview · empty stores · read-only · authentication disabled</div>}
    {children}</Fragment>;
}
