"use client";

import { useSyncExternalStore } from "react";

const DARK_MEDIA_QUERY = "(prefers-color-scheme: dark)";

function subscribe(onStoreChange: () => void): () => void {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
    return () => {};
  }
  const mq = window.matchMedia(DARK_MEDIA_QUERY);
  const handler = () => onStoreChange();
  if (typeof mq.addEventListener === "function") {
    mq.addEventListener("change", handler);
    return () => mq.removeEventListener("change", handler);
  }
  mq.addListener(handler);
  return () => mq.removeListener(handler);
}

function getSnapshot(): boolean {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
    return false;
  }
  return window.matchMedia(DARK_MEDIA_QUERY).matches;
}

function getServerSnapshot(): boolean {
  return false;
}

/**
 * Tracks the device's `prefers-color-scheme: dark` preference in real time.
 * Works both inside and outside `<ThemeProvider>` (e.g., unit tests).
 */
export function useDeviceDarkMode(): boolean {
  return useSyncExternalStore(subscribe, getSnapshot, getServerSnapshot);
}
