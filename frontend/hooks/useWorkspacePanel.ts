"use client";

import { useCallback, useEffect, useLayoutEffect, useState } from "react";

/** Keep map popovers mutually exclusive without coupling their renderers. */
export function useWorkspacePanel(name: string, viewport = false) {
  const [open, setOpen] = useState(false);
  const panelId = `workspace-panel-${name}`;
  const triggerId = `${panelId}-trigger`;
  const close = useCallback(() => setOpen(false), []);
  const dismiss = useCallback(() => {
    close();
    document.getElementById(triggerId)?.focus({ preventScroll: true });
  }, [close, triggerId]);
  const show = useCallback(() => {
    window.dispatchEvent(new CustomEvent("geoai:workspace-panel", { detail: name }));
    setOpen(true);
  }, [name]);
  useEffect(() => {
    const onPanel = (event: Event) => {
      if ((event as CustomEvent<string>).detail !== name) setOpen(false);
    };
    const onOpen = () => show();
    window.addEventListener(`geoai:open-${name}`, onOpen);
    window.addEventListener("geoai:workspace-panel", onPanel);
    if (viewport) window.addEventListener("geoai:toggle-focus", close);
    return () => {
      window.removeEventListener("geoai:workspace-panel", onPanel);
      window.removeEventListener("geoai:toggle-focus", close);
      window.removeEventListener(`geoai:open-${name}`, onOpen);
    };
  }, [name, show, close, viewport]);

  useLayoutEffect(() => {
    if (!open || !viewport) return;
    const slot = document.getElementById(panelId)?.closest<HTMLElement>(".workspace-viewport-panels");
    const canvas = slot?.closest(".workspace-map-viewport");
    const trigger = document.getElementById(triggerId);
    if (!slot || !canvas || !trigger) return;

    const align = () => {
      const bounds = canvas.getBoundingClientRect();
      const button = trigger.getBoundingClientRect();
      slot.style.setProperty("--panel-trigger-left", `${button.left - bounds.left}px`);
      slot.style.setProperty("--panel-trigger-right", `${button.right - bounds.left}px`);
      slot.style.setProperty("--panel-trigger-center", `${button.left + button.width / 2 - bounds.left}px`);
      slot.style.setProperty("--panel-trigger-bottom", `${button.bottom - bounds.top}px`);
    };
    align();
    const observer = new ResizeObserver(align);
    observer.observe(canvas);
    observer.observe(trigger);
    const controls = trigger.closest(".workspace-dock-controls");
    if (controls) observer.observe(controls);
    return () => observer.disconnect();
  }, [open, panelId, triggerId, viewport]);

  useEffect(() => {
    if (!open) return;
    const panel = document.getElementById(panelId);
    const trigger = document.getElementById(triggerId);
    const compass = panel?.closest(".workspace-map-viewport")?.querySelector('[aria-label="Camera orientation gizmo"]');
    if (viewport) panel?.focus({ preventScroll: true });
    const onPointer = (event: PointerEvent) => {
      if (event.target instanceof Node && !panel?.contains(event.target) && !trigger?.contains(event.target) && !compass?.contains(event.target)) close();
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || event.defaultPrevented) return;
      if (viewport) {
        event.preventDefault();
        dismiss();
      } else {
        close();
      }
    };
    if (viewport) document.addEventListener("pointerdown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", onPointer);
      document.removeEventListener("keydown", onKey);
    };
  }, [open, panelId, triggerId, viewport, close, dismiss]);

  return {
    open, show, close, dismiss,
    toggle: useCallback(() => open ? close() : show(), [open, close, show]),
    panelProps: { id: panelId, tabIndex: -1 },
    triggerProps: { id: triggerId, "aria-expanded": open, "aria-controls": open ? panelId : undefined },
  };
}
