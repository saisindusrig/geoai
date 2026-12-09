"use client";

import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import {
  AlertTriangle,
  Box,
  Layers,
  Mountain,
  Sparkles,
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
  const terrainReliefEnabled = useProjectStore((s) => s.terrainReliefEnabled);
  const setTerrainReliefEnabled = useProjectStore((s) => s.setTerrainReliefEnabled);
  const terrainReliefOpacity = useProjectStore((s) => s.terrainReliefOpacity);
  const setTerrainReliefOpacity = useProjectStore((s) => s.setTerrainReliefOpacity);

  const [open, setOpen] = useState(false);
  const [activeTab, setActiveTab] = useState<GisTabId>("scan");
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
    (terrainReliefEnabled ? 1 : 0) +
    (demMeta && surveyDemVisible ? 1 : 0);

  const visibleStatusNotice =
    statusNotice &&
    ((statusNotice.source === "reality_capture" && realityCapture.enabled) ||
      statusNotice.source === "survey_dem")
      ? statusNotice
      : null;

  useEffect(() => {
    const onOtherOpen = (event: Event) => {
      const detail = (event as CustomEvent<string>).detail;
      if (detail !== "gis") setOpen(false);
    };
    window.addEventListener("geoai:commandbar-popover-open", onOtherOpen as EventListener);
    return () => {
      window.removeEventListener("geoai:commandbar-popover-open", onOtherOpen as EventListener);
    };
  }, []);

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
      role="dialog"
      aria-label="3D Context & Live Satellite Layers"
      className={cn(
        "pointer-events-auto w-[316px] max-h-[460px] overflow-y-auto rounded-xl border border-border bg-white/95 p-3 text-xs shadow-xl backdrop-blur-md",
        !dockCardSlot && (placement === "top" ? "absolute bottom-10 left-0 z-50" : "absolute top-10 left-0 z-50"),
      )}
    >
          <div className="mb-2 flex items-center justify-between border-b border-border pb-1.5">
            <div className="flex items-center gap-1.5">
              <Layers className="size-3.5 text-primary" />
              <span className="text-xs font-semibold text-foreground">
                Reality Capture &amp; DEM
              </span>
            </div>
            <div className="flex items-center gap-1">
              {activeCount > 0 && (
                <button
                  type="button"
                  onClick={() => {
                    resetRealityCapture();
                    setStatusNotice(null);
                  }}
                  className="rounded-lg px-1.5 py-0.5 text-[10px] font-medium text-muted-foreground hover:bg-muted hover:text-foreground"
                >
                  Clear
                </button>
              )}
              <button
                type="button"
                onClick={() => setOpen(false)}
                aria-label="Close GIS layers"
                className="rounded-lg p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
              >
                <X className="size-3.5" />
              </button>
            </div>
          </div>

          {/* Section Tabs */}
          <div className="mb-2 grid grid-cols-2 gap-1 rounded-lg bg-muted/70 p-0.5">
            <button
              type="button"
              onClick={() => setActiveTab("scan")}
              className={cn(
                "rounded-lg px-2 py-1 text-[11px] font-medium transition-colors",
                activeTab === "scan"
                  ? "bg-white text-foreground shadow-sm"
                  : "text-muted-foreground hover:text-foreground"
              )}
            >
              3D Scan / LiDAR
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("dem")}
              className={cn(
                "rounded-lg px-2 py-1 text-[11px] font-medium transition-colors",
                activeTab === "dem"
                  ? "bg-white text-foreground shadow-sm"
                  : "text-muted-foreground hover:text-foreground"
              )}
            >
              Terrain &amp; DEM
            </button>
          </div>



          {/* TAB 2: Reality Capture & Scan (3D Gaussian Splats + LiDAR Point Clouds) */}
          {activeTab === "scan" && (
            <div className="space-y-2.5">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-1 text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
                  <Sparkles className="size-3" />
                  <span>Reality Capture &amp; Scan (3DGS / LiDAR)</span>
                </div>
                <button
                  type="button"
                  onClick={() => setRealityCapture({ enabled: !realityCapture.enabled })}
                  className={cn(
                    "rounded-md px-2 py-0.5 text-[10px] font-medium transition-colors",
                    realityCapture.enabled
                      ? "bg-primary/15 text-primary ring-1 ring-primary/40"
                      : "bg-muted text-muted-foreground"
                  )}
                >
                  {realityCapture.enabled ? "Visible" : "Hidden"}
                </button>
              </div>

              {/* Source Type */}
              <div className="grid grid-cols-2 gap-1">
                <button
                  type="button"
                  onClick={() => setRealityCapture({ sourceType: "tileset" })}
                  className={cn(
                    "rounded-lg border px-2 py-1 text-[11px] font-medium transition-colors",
                    realityCapture.sourceType === "tileset"
                      ? "border-primary bg-primary/15 text-primary"
                      : "border-border bg-white text-muted-foreground hover:text-foreground"
                  )}
                >
                  3D Tiles 1.1
                </button>
                <button
                  type="button"
                  onClick={() => setRealityCapture({ sourceType: "glb" })}
                  className={cn(
                    "rounded-lg border px-2 py-1 text-[11px] font-medium transition-colors",
                    realityCapture.sourceType === "glb"
                      ? "border-primary bg-primary/15 text-primary"
                      : "border-border bg-white text-muted-foreground hover:text-foreground"
                  )}
                >
                  Local .glb / .ifc
                </button>
              </div>

              {realityCapture.sourceType === "tileset" ? (
                <div className="space-y-1.5">
                  <label className="block text-[10px] font-medium text-muted-foreground">
                    3D Tiles 1.1 <code className="font-mono">tileset.json</code> URL (KHR_gaussian_splatting / LiDAR)
                  </label>
                  <div className="flex gap-1">
                    <input
                      type="url"
                      aria-label="3D Tileset URL"
                      placeholder="https://.../tileset.json"
                      value={tilesetDraftUrl}
                      onChange={(e) => setTilesetDraftUrl(e.target.value)}
                      className="h-7 flex-1 rounded-md border border-border bg-background px-2 text-[11px] text-foreground focus:outline-none focus:ring-1 focus:ring-primary"
                    />
                    <button
                      type="button"
                      onClick={() => {
                        setStatusNotice(null);
                        setRealityCapture({
                          enabled: Boolean(tilesetDraftUrl.trim()),
                          sourceType: "tileset",
                          tilesetUrl: tilesetDraftUrl.trim(),
                          anchorLat: effectiveAnchorLat,
                          anchorLng: effectiveAnchorLng,
                        });
                      }}
                      className="rounded-md bg-primary px-2.5 text-[11px] font-medium text-primary-foreground hover:bg-primary/90"
                    >
                      Load
                    </button>
                  </div>
                </div>
              ) : (
                <div className="space-y-1.5">
                  <input
                    ref={glbInputRef}
                    type="file"
                    accept=".glb,.gltf"
                    className="hidden"
                    onChange={(e) => handleGlbFileSelect(e.target.files?.[0])}
                  />
                  <input
                    ref={ifcInputRef}
                    type="file"
                    accept=".ifc"
                    className="hidden"
                    onChange={(e) => void handleIfcFileSelect(e.target.files?.[0])}
                  />
                  <button
                    type="button"
                    onClick={() => glbInputRef.current?.click()}
                    className="flex w-full items-center justify-center gap-1.5 rounded-md border border-dashed border-border bg-muted/40 px-2 py-2 text-[11px] font-medium text-foreground hover:bg-muted"
                  >
                    <Box className="size-3.5 text-primary" />
                    <span>
                      {realityCapture.localMeshName && !realityCapture.ifcElements
                        ? `Loaded: ${realityCapture.localMeshName}`
                        : "Choose .glb / .gltf Site Scan"}
                    </span>
                  </button>
                  <button
                    type="button"
                    disabled={ifcBusy || !projectId}
                    onClick={() => ifcInputRef.current?.click()}
                    className="flex w-full items-center justify-center gap-1.5 rounded-md border border-dashed border-primary/40 bg-primary/5 px-2 py-2 text-[11px] font-medium text-primary hover:bg-primary/10 disabled:opacity-50"
                  >
                    <Upload className="size-3.5" />
                    <span>
                      {ifcBusy
                        ? "Parsing IFC BIM…"
                        : realityCapture.ifcElements
                          ? `IFC: ${realityCapture.localMeshName}`
                          : "Import BIM (.ifc)"}
                    </span>
                  </button>
                </div>
              )}

              {/* Georeferencing Anchor (collapsible to keep card compact & zero-scroll) */}
              <details className="rounded-lg border border-border bg-muted/30 px-2 py-1.5">
                <summary className="cursor-pointer list-none flex items-center justify-between text-[10px] font-semibold uppercase tracking-wide text-muted-foreground hover:text-foreground">
                  <span>Georeferencing Anchor</span>
                  <span className="font-mono font-normal lowercase">{effectiveAnchorLat.toFixed(4)}, {effectiveAnchorLng.toFixed(4)}</span>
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
                        className="h-6 w-full rounded-lg border border-border bg-white px-1.5 font-mono text-[10px]"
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
                        className="h-6 w-full rounded-lg border border-border bg-white px-1.5 font-mono text-[10px]"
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
                        className="h-6 w-full rounded-lg border border-border bg-white px-1.5 font-mono text-[10px]"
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
                        className="h-6 w-full rounded-lg border border-border bg-white px-1.5 font-mono text-[10px]"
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
                        className="h-6 w-full rounded-lg border border-border bg-white px-1.5 font-mono text-[10px]"
                      />
                    </label>
                  </div>
                </div>
              </details>

              {/* LiDAR Point Cloud Shading & Styling */}
              {realityCapture.sourceType === "tileset" && (
                <div className="rounded-lg border border-border bg-muted/30 p-2 space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
                      LiDAR Point Cloud Shading
                    </span>
                    <button
                      type="button"
                      onClick={() =>
                        setRealityCapture({ pointCloudMode: !realityCapture.pointCloudMode })
                      }
                      className={cn(
                        "rounded px-1.5 py-0.5 text-[10px] font-medium",
                        realityCapture.pointCloudMode
                          ? "bg-primary/15 text-primary"
                          : "bg-muted text-muted-foreground"
                      )}
                    >
                      {realityCapture.pointCloudMode ? "EDL On" : "Off"}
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
                        onClick={() => setRealityCapture({ colorMode: mode.id })}
                        className={cn(
                          "rounded px-1.5 py-1 text-[10px] font-medium transition-colors",
                          realityCapture.colorMode === mode.id
                            ? "bg-primary/15 text-primary ring-1 ring-primary/40"
                            : "bg-white text-muted-foreground hover:text-foreground"
                        )}
                      >
                        {mode.label}
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}

          {/* TAB 3: Real-World Terrain Relief & Custom Drone DEM */}
          {activeTab === "dem" && (
            <div className="space-y-2.5">
              <div className="rounded-lg border border-border bg-muted/30 p-2.5 space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <div>
                    <div className="text-[11px] font-semibold text-foreground">
                      Real-World Terrain Relief
                    </div>
                    <div className="text-[10px] text-muted-foreground">
                      AWS Terrain Normals (no API key)
                    </div>
                  </div>
                  <button
                    type="button"
                    aria-label="Toggle Real-World Terrain Relief"
                    aria-pressed={terrainReliefEnabled}
                    onClick={() => setTerrainReliefEnabled(!terrainReliefEnabled)}
                    className={cn(
                      "rounded-md px-2 py-0.5 text-[10px] font-medium transition-colors",
                      terrainReliefEnabled
                        ? "bg-primary/15 text-primary ring-1 ring-primary/40"
                        : "bg-muted text-muted-foreground"
                    )}
                  >
                    {terrainReliefEnabled ? "On" : "Off"}
                  </button>
                </div>
                {terrainReliefEnabled && (
                  <label className="flex items-center justify-between gap-2 border-t border-border pt-2 text-[10px] text-muted-foreground">
                    <span>Relief Opacity</span>
                    <input
                      type="range"
                      aria-label="Real-World Terrain Relief Opacity"
                      min={0.05}
                      max={0.65}
                      step={0.05}
                      value={terrainReliefOpacity}
                      onChange={(e) => setTerrainReliefOpacity(Number(e.target.value))}
                      className="h-1.5 w-24 accent-[#0f766e]"
                    />
                    <span className="w-8 text-right font-mono text-foreground">
                      {Math.round(terrainReliefOpacity * 100)}%
                    </span>
                  </label>
                )}
              </div>

              <div className="flex items-center gap-1 text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
                <Mountain className="size-3" />
                <span>Custom Drone DEM / Survey Grid</span>
              </div>

              <input
                ref={demInputRef}
                type="file"
                accept=".tif,.tiff,.csv,.geojson,.json"
                className="hidden"
                onChange={(e) => void handleDemUpload(e.target.files?.[0])}
              />

              <button
                type="button"
                disabled={demBusy || !projectId}
                onClick={() => demInputRef.current?.click()}
                className="flex w-full items-center justify-center gap-1.5 rounded-md border border-dashed border-border bg-muted/40 px-2.5 py-2.5 text-[11px] font-medium text-foreground hover:bg-muted disabled:opacity-50"
              >
                <Upload className="size-3.5 text-primary" />
                <span>
                  {demBusy
                    ? "Parsing & storing DEM…"
                    : "Upload GeoTIFF (.tif), CSV, or GeoJSON"}
                </span>
              </button>

              {demError && (
                <div className="rounded-md border border-red-200 bg-red-50 px-2 py-1.5 text-[10px] text-red-700">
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
                      onClick={() => void handleRemoveDem()}
                      aria-label="Remove Survey DEM"
                      className="rounded p-1 text-muted-foreground hover:bg-red-50 hover:text-red-600"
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
              ) : (
                <p className="text-[10px] leading-relaxed text-muted-foreground">
                  Uploaded survey DEMs override global 30m terrain via bilinear interpolation in
                  site analysis and alignment profiles.
                </p>
              )}
            </div>
          )}

          {/* Non-blocking external provider status badge */}
          {visibleStatusNotice && (
            <div
              role="status"
              className={cn(
                "mt-2.5 flex items-start gap-1.5 rounded-md border px-2 py-1.5 text-[10px]",
                visibleStatusNotice.level === "error" || visibleStatusNotice.level === "warning"
                  ? "border-amber-200 bg-amber-50 text-amber-800"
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
        onClick={() => {
          const next = !open;
          setOpen(next);
          if (next) {
            window.dispatchEvent(
              new CustomEvent("geoai:commandbar-popover-open", { detail: "gis" }),
            );
          }
        }}
        aria-label="GIS & 3D context layers"
        aria-expanded={open}
        title="3D Context, Reality Capture & Drone DEM"
        className={cn(
          "relative flex size-7 items-center justify-center rounded-lg border transition-colors",
          activeCount > 0 || open
            ? "border-[#99f6e4] bg-[#f0fdfa] text-[#0f766e]"
            : "border-border bg-[#f8fafc] text-[#475569] hover:border-[#ccfbf1] hover:bg-[#f0fdfa] hover:text-[#0f766e]"
        )}
      >
        <Layers className="size-3.5" />
        {activeCount > 0 && (
          <span
            className={cn(
              "absolute top-1.5 right-1.5 size-1.5 rounded-full",
              visibleStatusNotice?.level === "warning" || visibleStatusNotice?.level === "error"
                ? "bg-amber-500"
                : "bg-[#0f766e]"
            )}
          />
        )}
      </button>

      {card && (dockCardSlot ? createPortal(card, dockCardSlot) : card)}
    </div>
  );
}
