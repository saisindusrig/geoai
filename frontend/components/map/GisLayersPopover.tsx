"use client";

import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useWorkspacePanel } from "@/hooks/useWorkspacePanel";
import {
  AlertTriangle,
  AudioLines,
  Camera,
  Link2,
  MapPin,
  Box,
  ChevronDown,
  Layers,
  Mountain,
  Trash2,
  Upload,
  X,
} from "lucide-react";

import {
  deleteSurveyDem,
  getSurveyDem,
  importProjectIfc,
  uploadSurveyDem,
  type SurveyDemData,
} from "@/lib/api";
import { cn } from "@/lib/utils";
import {
  useProjectStore,
  type PointCloudColorMode,
} from "@/stores/projectStore";

export interface GisLayerStatusEventDetail {
  source: "context3d" | "satellite" | "reality_capture" | "survey_dem";
  level: "info" | "warning" | "error";
  message: string;
}

interface GisLayersPopoverProps {
  projectId?: number;
  centerLat?: number | null;
  centerLng?: number | null;
  placement?: "bottom" | "top";
}

type GisTabId = "scan" | "dem";

const tileClassName = "flex min-h-10 flex-col items-center justify-center gap-0.5 rounded-md border border-border bg-background-secondary px-1 py-1 text-[10px] font-medium text-foreground-secondary hover:bg-muted aria-pressed:border-primary/40 aria-pressed:bg-primary/10 aria-pressed:text-primary disabled:opacity-50";

export default function GisLayersPopover({
  projectId,
  centerLat,
  centerLng,
  placement = "bottom",
}: GisLayersPopoverProps) {
  const realityCapture = useProjectStore((s) => s.realityCapture);
  const setRealityCapture = useProjectStore((s) => s.setRealityCapture);
  const resetRealityCapture = useProjectStore((s) => s.resetRealityCapture);

  const surveyDemVisible = useProjectStore((s) => s.surveyDemVisible);
  const setSurveyDemVisible = useProjectStore((s) => s.setSurveyDemVisible);
  const bumpSurveyDemVersion = useProjectStore((s) => s.bumpSurveyDemVersion);

  const { open, toggle, dismiss, panelProps, triggerProps } = useWorkspacePanel("gis", true);
  const [activeTab, setActiveTab] = useState<GisTabId>("scan");
  const [sourceDraft, setSourceDraft] = useState<"tileset" | "glb" | null>(null);
  const sourceType = sourceDraft ?? realityCapture.sourceType;
  const scanConfigured = Boolean(realityCapture.sourceType === "tileset" ? realityCapture.tilesetUrl : realityCapture.localMeshUrl);
  const [statusNotice, setStatusNotice] = useState<GisLayerStatusEventDetail | null>(null);
  const [tilesetDraftUrl, setTilesetDraftUrl] = useState(realityCapture.tilesetUrl);
  const [demMeta, setDemMeta] = useState<SurveyDemData | null>(null);
  const [demBusy, setDemBusy] = useState(false);
  const [demError, setDemError] = useState<string | null>(null);
  const [ifcBusy, setIfcBusy] = useState(false);

  const glbInputRef = useRef<HTMLInputElement | null>(null);
  const ifcInputRef = useRef<HTMLInputElement | null>(null);
  const demInputRef = useRef<HTMLInputElement | null>(null);
  const objectUrlRef = useRef<string | null>(null);

  const activeCount =
    (realityCapture.enabled ? 1 : 0) +
    (demMeta && surveyDemVisible ? 1 : 0);

  const visibleStatusNotice =
    statusNotice &&
    ((statusNotice.source === "reality_capture" && activeTab === "scan") ||
      (statusNotice.source === "survey_dem" && activeTab === "dem"))
      ? statusNotice
      : null;


  useEffect(() => {
    const onStatus = (event: Event) => {
      const custom = event as CustomEvent<GisLayerStatusEventDetail | null>;
      setStatusNotice(custom.detail ?? null);
    };
    window.addEventListener("geoai:gis-layer-status", onStatus as EventListener);
    return () => {
      window.removeEventListener("geoai:gis-layer-status", onStatus as EventListener);
    };
  }, []);

  useEffect(() => {
    return () => {
      if (objectUrlRef.current) {
        URL.revokeObjectURL(objectUrlRef.current);
        objectUrlRef.current = null;
      }
    };
  }, []);

  useEffect(() => {
    if (!projectId || !Number.isFinite(projectId)) return;
    let cancelled = false;
    void getSurveyDem(projectId)
      .then((res) => {
        if (!cancelled && res.available && res.dem) {
          setDemMeta(res.dem);
        }
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [projectId]);

  const effectiveAnchorLat = realityCapture.anchorLat ?? centerLat ?? 12.9716;
  const effectiveAnchorLng = realityCapture.anchorLng ?? centerLng ?? 77.5946;

  const handleGlbFileSelect = (file: File | undefined) => {
    if (!file) return;
    if (objectUrlRef.current) {
      URL.revokeObjectURL(objectUrlRef.current);
    }
    setSourceDraft(null);
    const url = URL.createObjectURL(file);
    objectUrlRef.current = url;
    setStatusNotice(null);
    setRealityCapture({
      enabled: true,
      sourceType: "glb",
      localMeshUrl: url,
      localMeshName: file.name,
      ifcElements: undefined,
      anchorLat: effectiveAnchorLat,
      anchorLng: effectiveAnchorLng,
    });
  };

  const handleIfcFileSelect = async (file: File | undefined) => {
    if (!file || !projectId) return;
    setIfcBusy(true);
    setStatusNotice(null);
    try {
      const res = await importProjectIfc(projectId, file);
      setSourceDraft(null);
      setRealityCapture({
        enabled: true,
        sourceType: "glb",
        localMeshUrl: res.glb_data_url,
        localMeshName: `${res.filename} (${res.element_count} IFC)`,
        ifcElements: res.elements,
        anchorLat: effectiveAnchorLat,
        anchorLng: effectiveAnchorLng,
      });
    } catch (err) {
      setStatusNotice({
        source: "reality_capture",
        level: "warning",
        message: err instanceof Error ? err.message : "Could not import IFC model.",
      });
    } finally {
      setIfcBusy(false);
    }
  };

  const handleDemUpload = async (file: File | undefined) => {
    if (!file || !projectId) return;
    setDemBusy(true);
    setDemError(null);
    try {
      const uploaded = await uploadSurveyDem(projectId, file);
      setDemMeta(uploaded);
      setSurveyDemVisible(true);
      bumpSurveyDemVersion();
    } catch (err) {
      setDemError(err instanceof Error ? err.message : "Failed to import survey DEM.");
    } finally {
      setDemBusy(false);
    }
  };

  const handleRemoveDem = async () => {
    if (!projectId) return;
    setDemBusy(true);
    setDemError(null);
    try {
      await deleteSurveyDem(projectId);
      setDemMeta(null);
      bumpSurveyDemVersion();
    } catch (err) {
      setDemError(err instanceof Error ? err.message : "Failed to remove survey DEM.");
    } finally {
      setDemBusy(false);
    }
  };

  const dockCardSlot = typeof document !== "undefined" ? document.getElementById("workspace-dock-card-slot") : null;
  const card = open ? (
    <div
      {...panelProps}
      role="dialog"
      aria-label="Reality Capture & DEM"
      data-workspace-popup="gis"
      className={cn(
        "workspace-viewport-panel pointer-events-auto w-[296px] max-h-[460px] overflow-y-auto rounded-xl border border-border bg-white/95 p-3 text-xs shadow-xl backdrop-blur-md dark:bg-[#25272B]/95",
        !dockCardSlot && (placement === "top" ? "absolute bottom-10 left-0 z-50" : "absolute top-10 left-0 z-50"),
      )}
    >
          <div className="workspace-viewport-panel-title mb-2 flex items-center justify-between border-b border-border pb-1.5">
            <div className="flex items-center gap-1.5">
              <Layers className="size-3.5 text-primary" />
              <span className="text-xs font-semibold text-foreground">
                Reality Capture &amp; DEM
              </span>
            </div>
            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={dismiss}
                aria-label="Close GIS layers"
                className="rounded-lg p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
              >
                <X className="size-3.5" />
              </button>
            </div>
          </div>

          <div role="group" aria-label="Data type" className="mb-2 grid grid-cols-2 gap-1.5">
            {([
              ["scan", "3D Scan / LiDAR", Camera],
              ["dem", "Drone DEM", Mountain],
            ] as const).map(([tab, label, Icon]) => (
              <button key={tab} type="button" aria-pressed={activeTab === tab} onClick={() => setActiveTab(tab)} className={tileClassName}>
                <Icon className="size-4" aria-hidden="true" />
                {label}
              </button>
            ))}
          </div>

          {activeTab === "scan" && (
            <section aria-label="Scan layer" className="space-y-2 border-t border-border pt-2">
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-[11px] font-semibold">Scan source</h3>
                {scanConfigured && (
                  <div className="flex items-center gap-2 text-[10px]">
                    <button
                      type="button"
                      aria-label="Show scan on map"
                      aria-pressed={realityCapture.enabled}
                      onClick={() => setRealityCapture({ enabled: !realityCapture.enabled })}
                      className="rounded-md border border-border px-2 py-0.5 text-muted-foreground aria-pressed:border-primary/40 aria-pressed:bg-primary/10 aria-pressed:text-primary"
                    >
                      {realityCapture.enabled ? "Visible" : "Hidden"}
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        resetRealityCapture();
                        setSourceDraft(null);
                        setTilesetDraftUrl("");
                        setStatusNotice(null);
                      }}
                      className="text-muted-foreground hover:text-foreground"
                    >
                      Clear scan
                    </button>
                  </div>
                )}
              </div>

              <div role="group" aria-label="Scan source type" className="grid grid-cols-2 gap-1.5">
                {([
                  ["tileset", "3D Tiles URL", Link2],
                  ["glb", "Local file", Box],
                ] as const).map(([source, label, Icon]) => (
                  <button key={source} type="button" aria-pressed={sourceType === source} onClick={() => setSourceDraft(source)} className={tileClassName}>
                    <Icon className="size-4" aria-hidden="true" />
                    {label}
                  </button>
                ))}
              </div>

              {sourceType === "tileset" ? (
                <form
                  className="space-y-1"
                  onSubmit={(event) => {
                    event.preventDefault();
                    const tilesetUrl = tilesetDraftUrl.trim();
                    let protocol = "";
                    try { protocol = new URL(tilesetUrl).protocol; } catch { /* Show the URL hint below. */ }
                    if (protocol !== "http:" && protocol !== "https:") {
                      setStatusNotice({ source: "reality_capture", level: "warning", message: "Enter an HTTP or HTTPS tileset URL." });
                      return;
                    }
                    setStatusNotice(null);
                    setSourceDraft(null);
                    setRealityCapture({
                      enabled: true,
                      sourceType: "tileset",
                      tilesetUrl,
                      anchorLat: effectiveAnchorLat,
                      anchorLng: effectiveAnchorLng,
                    });
                  }}
                >
                  <label htmlFor="gis-tileset-url" className="block text-[10px] font-medium text-muted-foreground">3D Tileset URL</label>
                  <div className="flex gap-1.5">
                    <input
                      id="gis-tileset-url"
                      type="url"
                      required
                      placeholder="https://.../tileset.json"
                      value={tilesetDraftUrl}
                      onChange={(event) => setTilesetDraftUrl(event.target.value)}
                      className="h-8 min-w-0 flex-1 rounded-md border border-border bg-background px-2 text-[11px] text-foreground focus:outline-none focus:ring-1 focus:ring-primary"
                    />
                    <button type="submit" disabled={!tilesetDraftUrl.trim()} className="rounded-md bg-primary px-3 text-[11px] font-medium text-primary-foreground hover:bg-primary/90 disabled:opacity-50">
                      Load
                    </button>
                  </div>
                </form>
              ) : (
                <div className="grid grid-cols-2 gap-1.5">
                  <input
                    ref={glbInputRef}
                    type="file"
                    accept=".glb,.gltf"
                    className="hidden"
                    onChange={(event) => {
                      handleGlbFileSelect(event.target.files?.[0]);
                      event.target.value = "";
                    }}
                  />
                  <input
                    ref={ifcInputRef}
                    type="file"
                    accept=".ifc"
                    className="hidden"
                    onChange={(event) => {
                      void handleIfcFileSelect(event.target.files?.[0]);
                      event.target.value = "";
                    }}
                  />
                  <button
                    type="button"
                    onClick={() => glbInputRef.current?.click()}
                    className={tileClassName}
                  >
                    <Box className="size-4" aria-hidden="true" />
                    Mesh (.glb / .gltf)
                  </button>
                  <button
                    type="button"
                    disabled={ifcBusy || !projectId}
                    title={!projectId ? "IFC import requires a project" : undefined}
                    onClick={() => ifcInputRef.current?.click()}
                    className={tileClassName}
                  >
                    <Upload className="size-4" aria-hidden="true" />
                    {ifcBusy ? "Importing IFC..." : "Import IFC"}
                  </button>
                  {realityCapture.sourceType === "glb" && realityCapture.localMeshName && (
                    <p className="col-span-2 truncate text-[10px] text-muted-foreground" title={realityCapture.localMeshName}>{realityCapture.localMeshName}</p>
                  )}
                </div>
              )}

              {/* Map anchor (collapsible to keep card compact & zero-scroll) */}
              <details className="group rounded-lg border border-border bg-muted/30 px-2 py-1.5">
                <summary className="flex cursor-pointer list-none items-center justify-between gap-2 text-[11px] font-medium hover:text-primary">
                  <span className="flex items-center gap-1.5"><MapPin className="size-3.5" aria-hidden="true" />Map anchor</span>
                  <span className="whitespace-nowrap font-mono font-normal">{effectiveAnchorLat.toFixed(4)}, {effectiveAnchorLng.toFixed(4)}</span>
                  <ChevronDown className="size-3 shrink-0 text-muted-foreground group-open:rotate-180" aria-hidden="true" />
                </summary>
                <div className="mt-1.5 space-y-1.5 border-t border-border/60 pt-1.5">
                  <div className="grid grid-cols-2 gap-1.5">
                    <label className="space-y-0.5">
                      <span className="text-[10px] text-muted-foreground">Lat (°)</span>
                      <input
                        type="number"
                        step="0.0001"
                        aria-label="Anchor Latitude"
                        value={effectiveAnchorLat}
                        onChange={(e) =>
                          setRealityCapture({ anchorLat: Number(e.target.value) })
                        }
                        className="h-6 w-full rounded-lg border border-border bg-white px-1.5 font-mono text-[10px] dark:bg-[#25272B]"
                      />
                    </label>
                    <label className="space-y-0.5">
                      <span className="text-[10px] text-muted-foreground">Lng (°)</span>
                      <input
                        type="number"
                        step="0.0001"
                        aria-label="Anchor Longitude"
                        value={effectiveAnchorLng}
                        onChange={(e) =>
                          setRealityCapture({ anchorLng: Number(e.target.value) })
                        }
                        className="h-6 w-full rounded-lg border border-border bg-white px-1.5 font-mono text-[10px] dark:bg-[#25272B]"
                      />
                    </label>
                  </div>
                  <div className="grid grid-cols-3 gap-1.5">
                    <label className="space-y-0.5">
                      <span className="text-[10px] text-muted-foreground">Alt (m)</span>
                      <input
                        type="number"
                        step="0.5"
                        aria-label="Anchor Altitude"
                        value={realityCapture.anchorAltM}
                        onChange={(e) =>
                          setRealityCapture({ anchorAltM: Number(e.target.value) || 0 })
                        }
                        className="h-6 w-full rounded-lg border border-border bg-white px-1.5 font-mono text-[10px] dark:bg-[#25272B]"
                      />
                    </label>
                    <label className="space-y-0.5">
                      <span className="text-[10px] text-muted-foreground">Heading (°)</span>
                      <input
                        type="number"
                        step="1"
                        aria-label="Scan Heading"
                        value={realityCapture.headingDeg}
                        onChange={(e) =>
                          setRealityCapture({ headingDeg: Number(e.target.value) || 0 })
                        }
                        className="h-6 w-full rounded-lg border border-border bg-white px-1.5 font-mono text-[10px] dark:bg-[#25272B]"
                      />
                    </label>
                    <label className="space-y-0.5">
                      <span className="text-[10px] text-muted-foreground">Scale</span>
                      <input
                        type="number"
                        step="0.05"
                        min="0.05"
                        aria-label="Scan Scale"
                        value={realityCapture.scale}
                        onChange={(e) =>
                          setRealityCapture({ scale: Number(e.target.value) || 1 })
                        }
                        className="h-6 w-full rounded-lg border border-border bg-white px-1.5 font-mono text-[10px] dark:bg-[#25272B]"
                      />
                    </label>
                  </div>
                </div>
              </details>

              {/* LiDAR Point Cloud Shading & Styling */}
              {sourceType === "tileset" && (
                <details className="group rounded-lg border border-border bg-muted/30">
                  <summary className="flex min-h-7 cursor-pointer list-none items-center justify-between px-2 text-[11px] font-medium">
                    <span className="flex items-center gap-1.5"><AudioLines className="size-3.5" aria-hidden="true" />Point cloud appearance</span>
                    <ChevronDown className="size-3 text-muted-foreground group-open:rotate-180" aria-hidden="true" />
                  </summary>
                  <div className="space-y-2 border-t border-border px-2 py-2">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[11px] text-muted-foreground">Eye-dome lighting</span>
                      <button
                        type="button"
                        onClick={() =>
                          setRealityCapture({ pointCloudMode: !realityCapture.pointCloudMode })
                        }
                        aria-pressed={realityCapture.pointCloudMode}
                        className={cn(
                          "rounded px-1.5 py-0.5 text-[10px] font-medium",
                          realityCapture.pointCloudMode
                            ? "bg-primary/15 text-primary"
                            : "bg-muted text-muted-foreground"
                        )}
                      >
                        {realityCapture.pointCloudMode ? "On" : "Off"}
                      </button>
                    </div>

                    <label className="block space-y-1">
                      <div className="flex items-center justify-between text-[10px]">
                        <span className="text-muted-foreground">Point Size</span>
                        <span className="font-mono text-foreground">{realityCapture.pointSize} px</span>
                      </div>
                      <input
                        type="range"
                        aria-label="LiDAR Point Size"
                        min={1}
                        max={8}
                        step={1}
                        value={realityCapture.pointSize}
                        onChange={(e) => setRealityCapture({ pointSize: Number(e.target.value) })}
                        className="h-1.5 w-full cursor-pointer accent-primary"
                      />
                    </label>

                    <div className="grid grid-cols-2 gap-1">
                      {(
                        [
                          { id: "rgb", label: "Original RGB Scan" },
                          { id: "elevation", label: "Elevation Height Ramp" },
                        ] as Array<{ id: PointCloudColorMode; label: string }>
                      ).map((mode) => (
                        <button
                          key={mode.id}
                          type="button"
                          aria-pressed={realityCapture.colorMode === mode.id}
                          onClick={() => setRealityCapture({ colorMode: mode.id })}
                          className={cn(
                            "rounded px-1.5 py-1 text-[10px] font-medium transition-colors",
                            realityCapture.colorMode === mode.id
                              ? "bg-primary/15 text-primary ring-1 ring-primary/40"
                              : "bg-white text-muted-foreground hover:text-foreground dark:bg-[#25272B]"
                          )}
                        >
                          {mode.label}
                        </button>
                      ))}
                    </div>
                  </div>
                </details>
              )}
            </section>
          )}

          {activeTab === "dem" && (
            <section aria-label="Drone elevation data" className="space-y-2 border-t border-border pt-2">

              <input
                ref={demInputRef}
                type="file"
                accept=".tif,.tiff,.csv,.geojson,.json"
                className="hidden"
                onChange={(event) => {
                  void handleDemUpload(event.target.files?.[0]);
                  event.target.value = "";
                }}
              />

              <button
                type="button"
                disabled={demBusy || !projectId}
                title={!projectId ? "DEM upload requires a project" : undefined}
                onClick={() => demInputRef.current?.click()}
                className={cn(tileClassName, "w-full")}
              >
                <Upload className="size-3.5 text-primary" />
                <span>
                  {demBusy
                    ? "Parsing & storing DEM…"
                    : "Upload GeoTIFF (.tif), CSV, or GeoJSON"}
                </span>
              </button>

              {demError && (
                <div role="alert" className="rounded-md border border-red-200 bg-red-50 px-2 py-1.5 text-[10px] text-red-700 dark:border-[#F87171]/40 dark:bg-[#381F22] dark:text-[#FCA5A5]">
                  {demError}
                </div>
              )}

              {demMeta ? (
                <div className="rounded-lg border border-border bg-muted/30 p-2.5 space-y-2">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="truncate text-[11px] font-semibold text-foreground">
                        {demMeta.filename}
                      </div>
                      <div className="font-mono text-[10px] text-muted-foreground">
                        {demMeta.rows}×{demMeta.cols} grid · {demMeta.min_elevation_m.toFixed(1)}m –{" "}
                        {demMeta.max_elevation_m.toFixed(1)}m
                      </div>
                    </div>
                    <button
                      type="button"
                      disabled={demBusy}
                      onClick={() => void handleRemoveDem()}
                      aria-label="Remove Survey DEM"
                      className="rounded p-1 text-muted-foreground hover:bg-red-50 hover:text-red-600 dark:hover:bg-[#381F22]"
                    >
                      <Trash2 className="size-3.5" />
                    </button>
                  </div>

                  <div className="flex items-center justify-between border-t border-border pt-2">
                    <span className="text-[11px] font-medium text-foreground">
                      Shaded Elevation Relief
                    </span>
                    <button
                      type="button"
                      aria-label="Show shaded elevation relief"
                      aria-pressed={surveyDemVisible}
                      onClick={() => setSurveyDemVisible(!surveyDemVisible)}
                      className={cn(
                        "rounded-md px-2 py-0.5 text-[10px] font-medium transition-colors",
                        surveyDemVisible
                          ? "bg-primary/15 text-primary ring-1 ring-primary/40"
                          : "bg-muted text-muted-foreground"
                      )}
                    >
                      {surveyDemVisible ? "On" : "Off"}
                    </button>
                  </div>
                </div>
              ) : null}
            </section>
          )}

          {/* Non-blocking external provider status badge */}
          {visibleStatusNotice && (
            <div
              role="status"
              className={cn(
                "mt-2.5 flex items-start gap-1.5 rounded-md border px-2 py-1.5 text-[10px]",
                visibleStatusNotice.level === "error" || visibleStatusNotice.level === "warning"
                  ? "border-amber-200 bg-amber-50 text-amber-800 dark:border-[#F5B94A]/40 dark:bg-[#332714] dark:text-[#FCD581]"
                  : "border-border bg-muted/60 text-muted-foreground"
              )}
            >
              <AlertTriangle className="mt-0.5 size-3 shrink-0" />
              <span>{visibleStatusNotice.message}</span>
            </div>
          )}


        </div>
  ) : null;

  return (
    <div className="relative flex items-center">
      <button
        type="button"
        {...triggerProps}
        onClick={toggle}
        aria-label="Reality Capture & DEM"
        title="Reality Capture & DEM"
        className={cn(
          "workspace-dock-panel-trigger relative flex size-7 items-center justify-center rounded-lg border transition-colors",
          activeCount > 0 || open
            ? "border-[#99f6e4] bg-[#f0fdfa] text-[#0f766e] dark:border-white/45 dark:bg-white/12 dark:text-white"
            : "border-border bg-[#f8fafc] text-[#475569] hover:border-[#ccfbf1] hover:bg-[#f0fdfa] hover:text-[#0f766e] dark:bg-[#18191C] dark:text-[#B8C0CC] dark:hover:border-white/60 dark:hover:bg-white/10 dark:hover:text-white"
        )}
      >
        <Layers className="size-3.5 shrink-0" aria-hidden="true" />
        <span className="workspace-dock-trigger-label hidden">Reality Capture &amp; DEM</span>
        {activeCount > 0 && (
          <span
            className={cn(
              "absolute top-1.5 right-1.5 size-1.5 rounded-full",
              visibleStatusNotice?.level === "warning" || visibleStatusNotice?.level === "error"
                ? "bg-amber-500"
                : "bg-[#0f766e] dark:bg-white"
            )}
          />
        )}
      </button>

      {card && (dockCardSlot ? createPortal(card, dockCardSlot) : card)}
    </div>
  );
}
