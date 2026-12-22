"use client";

import { useEffect, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { api } from "@/lib/api";

export default function EmptyProjectStarter({ projectId, active, hasSite, children }: { projectId?: number; active: boolean; hasSite: boolean; children: ReactNode }) {
  const [status, setStatus] = useState<{ projectId: number; empty: boolean } | null>(null);
  const [dismissedProject, setDismissedProject] = useState<number | null>(null);
  const dismiss = () => {
    if (!projectId) return;
    setDismissedProject(projectId);
    try { sessionStorage.setItem(`geoai-starter-dismissed-${projectId}`, "true"); } catch { /* Session storage may be unavailable. */ }
  };
  useEffect(() => {
    const hide = () => {
      if (!projectId) return;
      setDismissedProject(projectId);
      try { sessionStorage.setItem(`geoai-starter-dismissed-${projectId}`, "true"); } catch { /* Best effort. */ }
    };
    window.addEventListener("geoai:assistant-opened", hide);
    return () => window.removeEventListener("geoai:assistant-opened", hide);
  }, [projectId]);
  useEffect(() => {
    if (!projectId || !active || hasSite) return;
    let live = true;
    api.get<{ isEmpty: boolean }>(`/api/projects/${projectId}/workspace-state`).then(result => {
      if (live) {
        try { if (sessionStorage.getItem(`geoai-starter-dismissed-${projectId}`)) setDismissedProject(projectId); } catch { /* Best effort. */ }
        setStatus({ projectId, empty: result.isEmpty });
      }
    }).catch(() => { if (live) setStatus({ projectId, empty: false }); });
    return () => { live = false; };
  }, [projectId, active, hasSite]);
  if (!projectId || !active || hasSite || status?.projectId !== projectId || !status.empty || dismissedProject === projectId) return children;
  const start = (event: string) => {
    dismiss();
    window.dispatchEvent(new CustomEvent(event));
  };
  const viewport = typeof document !== "undefined" ? document.querySelector(".workspace-map-viewport") : null;
  const card = (
    <section aria-label="Empty project starter" className={viewport ? "pointer-events-auto absolute left-1/2 top-1/2 z-30 w-[min(92vw,440px)] -translate-x-1/2 -translate-y-1/2 space-y-3 rounded-2xl border border-border bg-background/95 p-5 text-center shadow-xl backdrop-blur-md" : "pointer-events-auto mx-auto w-full max-w-md space-y-3 rounded-2xl border border-border bg-background/95 p-5 text-center shadow-lg backdrop-blur-md"}>
      <div className="relative flex items-center justify-center"><p className="text-sm font-semibold text-foreground">Start anywhere.</p><button type="button" aria-label="Dismiss first-run actions" className="absolute right-0 text-xs text-muted-foreground hover:text-foreground" onClick={dismiss}>Dismiss</button></div>
      <p className="text-xs leading-relaxed text-muted-foreground">Describe what you want to build, select a site on the map, draw an area or route, or import site information.</p>
      <div className="flex flex-wrap justify-center gap-2">
        <button type="button" className="rounded-xl border border-primary/30 bg-primary/5 px-3.5 py-2 text-xs font-medium text-primary transition hover:bg-primary/10" onClick={() => start("geoai:open-copilot")}>Ask StruvoCivil Assistant</button>
        <button type="button" className="rounded-xl border border-border bg-white px-3.5 py-2 text-xs font-medium text-foreground transition hover:bg-muted/60 dark:bg-[#25272B]" onClick={() => start("geoai:open-drawing")}>Draw / select site</button>
      </div>
      <div className="pointer-events-auto flex justify-center pt-1">{children}</div>
    </section>
  );
  return viewport ? createPortal(card, viewport) : card;
}
