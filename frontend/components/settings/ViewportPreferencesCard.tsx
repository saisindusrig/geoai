"use client";

import { Check, Keyboard, Monitor, Sparkles } from "lucide-react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { toast } from "@/lib/toast";
import { useUserPreferences, type AssistantDetail, type GraphicsQuality } from "@/lib/user-preferences";

const GRAPHICS_OPTIONS: { value: GraphicsQuality; label: string; detail: string }[] = [
  { value: "auto", label: "Auto", detail: "Balanced" },
  { value: "high", label: "High", detail: "Full terrain" },
  { value: "low", label: "Performance", detail: "Smooth" },
];

const ASSISTANT_OPTIONS: { value: AssistantDetail; label: string; detail: string }[] = [
  { value: "concise", label: "Concise", detail: "Fast summaries" },
  { value: "detailed", label: "Detailed", detail: "Full breakdown" },
];

const VIEWPORT_CONTROLS = [
  { keys: "Left Drag", label: "Orbit 3D scene" },
  { keys: "Right Drag", label: "Pan across terrain" },
  { keys: "Scroll", label: "Zoom camera" },
  { keys: "Section & X-Ray", label: "Inspect interior slabs & beams" },
];

export default function ViewportPreferencesCard() {
  const { preferences, updatePreferences } = useUserPreferences();

  const updateQuality = (quality: GraphicsQuality) => {
    updatePreferences({ graphicsQuality: quality });
    toast("3D graphics quality updated", { variant: "success" });
  };

  const toggleSetting = (key: "showMapLabels" | "autoSnapTerrain" | "showGridHelper", label: string) => {
    updatePreferences({ [key]: !preferences[key] });
    toast(`${label} ${!preferences[key] ? "enabled" : "disabled"}`, { variant: "success" });
  };

  return (
    <div className="grid gap-6 xl:grid-cols-2">
      <Card className="h-full rounded-2xl border-border bg-white shadow-xs">
        <CardHeader className="flex-row items-start gap-3 space-y-0">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-primary/10 text-primary">
            <Monitor className="h-5 w-5" />
          </div>
          <div className="min-w-0 flex-1">
            <CardTitle>3D viewport &amp; terrain</CardTitle>
            <CardDescription>Control rendering detail, map overlays, and elevation snapping</CardDescription>
          </div>
        </CardHeader>
        <CardContent className="space-y-5">
          <div>
            <p className="text-xs font-semibold text-foreground-secondary">Graphics quality</p>
            <div className="mt-2 grid grid-cols-3 gap-2" role="radiogroup" aria-label="Graphics quality">
              {GRAPHICS_OPTIONS.map((opt) => {
                const active = preferences.graphicsQuality === opt.value;
                return (
                  <button
                    key={opt.value}
                    type="button"
                    role="radio"
                    aria-checked={active}
                    onClick={() => updateQuality(opt.value)}
                    className={`flex flex-col items-start rounded-xl border px-3 py-2.5 text-left transition ${
                      active
                        ? "border-primary bg-primary/8 text-foreground shadow-xs"
                        : "border-border bg-[#f8fafc] text-foreground-secondary hover:border-[#cbd5e1] hover:bg-white"
                    }`}
                  >
                    <div className="flex w-full items-center justify-between gap-1">
                      <span className="text-xs font-semibold">{opt.label}</span>
                      {active && <Check className="size-3.5 text-primary" />}
                    </div>
                    <span className="text-[11px] text-muted-foreground">{opt.detail}</span>
                  </button>
                );
              })}
            </div>
          </div>

          <div className="space-y-2.5 border-t border-border pt-4">
            <label className="flex cursor-pointer items-center justify-between gap-4 rounded-xl border border-border bg-[#f8fafc] px-3.5 py-2.5 transition hover:bg-white">
              <div>
                <p className="text-xs font-semibold text-foreground">Satellite map labels</p>
                <p className="text-[11px] text-muted-foreground">Show roads and landmark names over imagery</p>
              </div>
              <input
                type="checkbox"
                checked={preferences.showMapLabels}
                onChange={() => toggleSetting("showMapLabels", "Satellite map labels")}
                className="size-4 accent-[#0f766e]"
              />
            </label>

            <label className="flex cursor-pointer items-center justify-between gap-4 rounded-xl border border-border bg-[#f8fafc] px-3.5 py-2.5 transition hover:bg-white">
              <div>
                <p className="text-xs font-semibold text-foreground">Snap structures to terrain</p>
                <p className="text-[11px] text-muted-foreground">Automatically align base elevations to ground DEM</p>
              </div>
              <input
                type="checkbox"
                checked={preferences.autoSnapTerrain}
                onChange={() => toggleSetting("autoSnapTerrain", "Terrain snapping")}
                className="size-4 accent-[#0f766e]"
              />
            </label>

            <label className="flex cursor-pointer items-center justify-between gap-4 rounded-xl border border-border bg-[#f8fafc] px-3.5 py-2.5 transition hover:bg-white">
              <div>
                <p className="text-xs font-semibold text-foreground">Show 3D reference grid</p>
                <p className="text-[11px] text-muted-foreground">Display ground plane scale grid in 3D Model mode</p>
              </div>
              <input
                type="checkbox"
                checked={preferences.showGridHelper}
                onChange={() => toggleSetting("showGridHelper", "3D reference grid")}
                className="size-4 accent-[#0f766e]"
              />
            </label>
          </div>
        </CardContent>
      </Card>

      <div className="flex flex-col gap-6">
        <Card className="rounded-2xl border-border bg-white shadow-xs">
          <CardHeader className="flex-row items-start gap-3 space-y-0">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-primary/10 text-primary">
              <Sparkles className="h-5 w-5" />
            </div>
            <div className="min-w-0 flex-1">
              <CardTitle>StruvoCivil Assistant</CardTitle>
              <CardDescription>Tune how the AI copilot summarizes site analysis and 3D edits</CardDescription>
            </div>
          </CardHeader>
          <CardContent>
            <p className="text-xs font-semibold text-foreground-secondary">Response detail</p>
            <div className="mt-2 grid grid-cols-2 gap-2.5" role="radiogroup" aria-label="Assistant response style">
              {ASSISTANT_OPTIONS.map((opt) => {
                const active = preferences.assistantDetail === opt.value;
                return (
                  <button
                    key={opt.value}
                    type="button"
                    role="radio"
                    aria-checked={active}
                    onClick={() => {
                      updatePreferences({ assistantDetail: opt.value });
                      toast("Assistant response style updated", { variant: "success" });
                    }}
                    className={`flex items-center justify-between rounded-xl border px-3.5 py-3 text-left transition ${
                      active
                        ? "border-primary bg-primary/8 text-foreground shadow-xs"
                        : "border-border bg-[#f8fafc] text-foreground-secondary hover:border-[#cbd5e1] hover:bg-white"
                    }`}
                  >
                    <div>
                      <div className="text-xs font-semibold">{opt.label}</div>
                      <div className="text-[11px] text-muted-foreground">{opt.detail}</div>
                    </div>
                    {active && <Check className="size-3.5 text-primary" />}
                  </button>
                );
              })}
            </div>
          </CardContent>
        </Card>

        <Card className="flex-1 rounded-2xl border-border bg-white shadow-xs">
          <CardHeader className="flex-row items-start gap-3 space-y-0 pb-3">
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-muted text-foreground-secondary">
              <Keyboard className="h-4 w-4" />
            </div>
            <div>
              <CardTitle className="text-sm">3D navigation reference</CardTitle>
              <CardDescription className="text-xs">Quick camera controls in the workspace</CardDescription>
            </div>
          </CardHeader>
          <CardContent className="divide-y divide-border pt-0">
            {VIEWPORT_CONTROLS.map((item) => (
              <div key={item.keys} className="flex items-center justify-between py-2.5 text-xs">
                <span className="text-foreground-secondary">{item.label}</span>
                <kbd className="rounded-lg border border-border bg-[#f8fafc] px-2 py-0.5 font-mono text-[11px] font-medium text-foreground">
                  {item.keys}
                </kbd>
              </div>
            ))}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
