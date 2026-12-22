"use client";

import { DEMO_PROJECT_ID } from "@/lib/navigation";

/** Demo seeding is disabled; returns the static fallback constant without API calls. */
export function useDemoProjectId(): number {
  return DEMO_PROJECT_ID;
}
