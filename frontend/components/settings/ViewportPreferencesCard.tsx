"use client";

import { useEffect, useState } from "react";
import { Check, Cpu, HardDrive, Keyboard, Monitor, Sparkles, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { clearLocalCache, formatCacheBytes, getLocalCacheStats, type LocalCacheStats } from "@/lib/local-cache";
import { detectLocalHardware, type LocalHardwareProfile } from "@/lib/local-hardware";
import { toast } from "@/lib/toast";
import { useUserPreferences, type AssistantDetail, type GraphicsQuality } from "@/lib/user-preferences";

const GRAPHICS_OPTIONS: { value: GraphicsQuality; label: string; detail: string }[] = [
  { value: "auto", label: "Auto", detail: "Device-tuned" },
  { value: "high", label: "High", detail: "Full terrain" },
  { value: "balanced", label: "Balanced", detail: "Crisp & fast" },
  { value: "performance", label: "Performance", detail: "Max FPS" },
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
  const [hardware, setHardware] = useState<LocalHardwareProfile | null>(null);
  const [cacheStats, setCacheStats] = useState<LocalCacheStats | null>(null);
  const [clearingCache, setClearingCache] = useState(false);

  useEffect(() => {
    let active = true;
    void detectLocalHardware().then((profile) => {
      if (active) setHardware(profile);
    });
    void getLocalCacheStats().then((stats) => {
      if (active) setCacheStats(stats);
    });
    return () => {
      active = false;
    };
  }, []);

  const updateQuality = (quality: GraphicsQuality) => {
    updatePreferences({ graphicsQuality: quality });
    toast("3D graphics quality updated", { variant: "success" });
  };

  const toggleSetting = (
    key: "showMapLabels" | "autoSnapTerrain" | "showGridHelper" | "enableLocalWorkers" | "enableLocalAssetCache",
    label: string,
  ) => {
    updatePreferences({ [key]: !preferences[key] });
    toast(`${label} ${!preferences[key] ? "enabled" : "disabled"}`, { variant: "success" });
  };

  const handleClearCache = async () => {
    setClearingCache(true);
    try {
      await clearLocalCache();
      const next = await getLocalCacheStats();
      setCacheStats(next);
      toast("Local browser asset cache cleared", { variant: "success" });
    } finally {
      setClearingCache(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="grid gap-6 xl:grid-cols-2">
        <Card className="h-full rounded-2xl border-border bg-white shadow-xs dark:bg-[#25272B]">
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
              <div className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-4" role="radiogroup" aria-label="Graphics quality">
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
                          : "border-border bg-[#f8fafc] text-foreground-secondary hover:border-[#cbd5e1] hover:bg-white dark:hover:bg-[#2E3137] dark:bg-[#18191C] dark:hover:border-[#4A505A]"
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
              <label className="flex cursor-pointer items-center justify-between gap-4 rounded-xl border border-border bg-[#f8fafc] px-3.5 py-2.5 transition hover:bg-white dark:hover:bg-[#2E3137] dark:bg-[#18191C]">
                <div>
                  <p className="text-xs font-semibold text-foreground">Satellite map labels</p>
                  <p className="text-[11px] text-muted-foreground">Show roads and landmark names over imagery</p>
                </div>
                <input
                  type="checkbox"
                  checked={preferences.showMapLabels}
                  onChange={() => toggleSetting("showMapLabels", "Satellite map labels")}
                  className="size-4 accent-[#0f766e] dark:accent-white"
                />
              </label>

              <label className="flex cursor-pointer items-center justify-between gap-4 rounded-xl border border-border bg-[#f8fafc] px-3.5 py-2.5 transition hover:bg-white dark:hover:bg-[#2E3137] dark:bg-[#18191C]">
                <div>
                  <p className="text-xs font-semibold text-foreground">Snap structures to terrain</p>
                  <p className="text-[11px] text-muted-foreground">Automatically align base elevations to ground DEM</p>
                </div>
                <input
                  type="checkbox"
                  checked={preferences.autoSnapTerrain}
                  onChange={() => toggleSetting("autoSnapTerrain", "Terrain snapping")}
                  className="size-4 accent-[#0f766e] dark:accent-white"
                />
              </label>

              <label className="flex cursor-pointer items-center justify-between gap-4 rounded-xl border border-border bg-[#f8fafc] px-3.5 py-2.5 transition hover:bg-white dark:hover:bg-[#2E3137] dark:bg-[#18191C]">
                <div>
                  <p className="text-xs font-semibold text-foreground">Show 3D reference grid</p>
                  <p className="text-[11px] text-muted-foreground">Display ground plane scale grid in 3D Model mode</p>
                </div>
                <input
                  type="checkbox"
                  checked={preferences.showGridHelper}
                  onChange={() => toggleSetting("showGridHelper", "3D reference grid")}
                  className="size-4 accent-[#0f766e] dark:accent-white"
                />
              </label>
            </div>
          </CardContent>
        </Card>

        <div className="flex flex-col gap-6">
          <Card className="rounded-2xl border-border bg-white shadow-xs dark:bg-[#25272B]">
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
                          : "border-border bg-[#f8fafc] text-foreground-secondary hover:border-[#cbd5e1] hover:bg-white dark:hover:bg-[#2E3137] dark:bg-[#18191C] dark:hover:border-[#4A505A]"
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

          <Card className="flex-1 rounded-2xl border-border bg-white shadow-xs dark:bg-[#25272B]">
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
                  <kbd className="rounded-lg border border-border bg-[#f8fafc] px-2 py-0.5 font-mono text-[11px] font-medium text-foreground dark:bg-[#18191C]">
                    {item.keys}
                  </kbd>
                </div>
              ))}
            </CardContent>
          </Card>
        </div>
      </div>

      <Card className="rounded-2xl border-border bg-white shadow-xs dark:bg-[#25272B]">
        <CardHeader className="flex-row items-start justify-between gap-3 space-y-0">
          <div className="flex items-start gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-primary/10 text-primary">
              <Cpu className="h-5 w-5" />
            </div>
            <div>
              <CardTitle>Local device compute (GPU, CPU &amp; RAM)</CardTitle>
              <CardDescription>
                Uses your browser&apos;s hardware for 3D rendering, CAD mesh decoding, and geometry checks
              </CardDescription>
            </div>
          </div>
          {hardware && (
            <span className="text-[11px] font-medium text-foreground-secondary">
              Auto recommends: <strong className="capitalize text-primary">{hardware.recommendedQuality}</strong>
            </span>
          )}
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-3">
            <div className="rounded-xl border border-border bg-[#f8fafc] px-3.5 py-3 dark:bg-[#18191C]">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">Local GPU</p>
              <p className="mt-1 truncate text-xs font-semibold text-foreground" title={hardware?.gpuRenderer ?? "Detecting"}>
                {hardware?.gpuRenderer ?? "Browser WebGL GPU"}
              </p>
              <p className="mt-0.5 text-[11px] text-muted-foreground">
                {hardware ? `${hardware.webgl2 ? "WebGL2" : "WebGL"} · ${hardware.webgpu ? "WebGPU ready" : "WebGPU unavailable"} · ${hardware.gpuTier}` : "Detecting…"}
              </p>
            </div>

            <div className="rounded-xl border border-border bg-[#f8fafc] px-3.5 py-3 dark:bg-[#18191C]">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">Local CPU</p>
              <p className="mt-1 text-xs font-semibold text-foreground">
                {hardware ? `${hardware.cpuCores} logical cores` : "Detecting…"}
              </p>
              <p className="mt-0.5 text-[11px] text-muted-foreground">
                {hardware ? `Up to ${hardware.workerPoolSize} Web Worker thread${hardware.workerPoolSize > 1 ? "s" : ""}` : "Sizing worker pool…"}
              </p>
            </div>

            <div className="rounded-xl border border-border bg-[#f8fafc] px-3.5 py-3 dark:bg-[#18191C]">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">Local RAM &amp; Cache</p>
              <p className="mt-1 text-xs font-semibold text-foreground">
                {hardware
                  ? `${hardware.deviceMemoryGb ? `${hardware.deviceMemoryGb} GB` : "Standard"} (${hardware.memoryTier} tier)`
                  : "Detecting…"}
              </p>
              <p className="mt-0.5 text-[11px] text-muted-foreground">
                {cacheStats?.supported
                  ? `Cache: ${formatCacheBytes(cacheStats.usedBytes)} / ${formatCacheBytes(cacheStats.budgetBytes)} (${cacheStats.entryCount} items)`
                  : "IndexedDB cache unavailable"}
              </p>
            </div>
          </div>

          <div className="grid gap-2.5 border-t border-border pt-4 md:grid-cols-2">
            <label className="flex cursor-pointer items-center justify-between gap-4 rounded-xl border border-border bg-[#f8fafc] px-3.5 py-2.5 transition hover:bg-white dark:hover:bg-[#2E3137] dark:bg-[#18191C]">
              <div>
                <p className="text-xs font-semibold text-foreground">Offload geometry to local Web Workers</p>
                <p className="text-[11px] text-muted-foreground">Decode CAD meshes and overlap checks off the UI thread</p>
              </div>
              <input
                type="checkbox"
                checked={preferences.enableLocalWorkers}
                onChange={() => toggleSetting("enableLocalWorkers", "Local Web Workers")}
                className="size-4 accent-[#0f766e] dark:accent-white"
              />
            </label>

            <label className="flex cursor-pointer items-center justify-between gap-4 rounded-xl border border-border bg-[#f8fafc] px-3.5 py-2.5 transition hover:bg-white dark:hover:bg-[#2E3137] dark:bg-[#18191C]">
              <div>
                <p className="text-xs font-semibold text-foreground">Cache verified meshes locally</p>
                <p className="text-[11px] text-muted-foreground">Store SHA-256 verified mesh buffers in IndexedDB after auth</p>
              </div>
              <input
                type="checkbox"
                checked={preferences.enableLocalAssetCache}
                onChange={() => toggleSetting("enableLocalAssetCache", "Local mesh cache")}
                className="size-4 accent-[#0f766e] dark:accent-white"
              />
            </label>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border bg-[#f8fafc] px-3.5 py-2.5 dark:bg-[#18191C]">
            <div className="flex items-center gap-2 text-xs text-foreground-secondary">
              <HardDrive className="size-4 text-muted-foreground" />
              <span>Authoritative BOQ, structural checks, and signed exports always stay on the StruvoCivil server.</span>
            </div>
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={clearingCache || !cacheStats?.supported}
              onClick={() => void handleClearCache()}
              className="gap-1.5"
            >
              <Trash2 className="size-3.5" />
              {clearingCache ? "Clearing…" : "Clear local cache"}
            </Button>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
