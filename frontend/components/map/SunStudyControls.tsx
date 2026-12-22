"use client";

/* eslint-disable react-hooks/immutability -- Cesium Viewer is an external imperative engine; effects intentionally update its clock and renderer. */

import { useEffect, useId, useRef, useState } from "react";
import CameraGizmo from "./CameraGizmo";
import { createPortal } from "react-dom";
import { useWorkspaceMap } from "@/components/layout/WorkspaceMapContext";

import { Sun, X, Upload, ChartNoAxesCombined, Waves, Mountain, Building2, Shovel, XCircle, Layers, TriangleRight, Compass } from "lucide-react";

import type { Viewer } from "cesium";

import { api, formatApiErrorMessage } from "@/lib/api";

import { useProjectStore } from "@/stores/projectStore";
import { computeCutFill } from "@/lib/geo/earthwork";
import { parseSurveyCsv } from "@/lib/geo/surveyCsv";
import { cameraSurfaceFloor } from "@/lib/camera-surface";
import { useWorkspacePanel } from "@/hooks/useWorkspacePanel";
import { cn } from "@/lib/utils";
import WorkspaceMapControl from "@/components/layout/WorkspaceMapControl";

import { localDateTimeToUtc, localDateTimeValue, type EngineeringMapPreferences } from "@/lib/sun-study";



const toolButtonClassName = "flex min-h-10 flex-col items-center justify-center gap-0.5 rounded-md border border-border bg-background-secondary px-1 py-1 text-[10px] font-medium text-foreground-secondary hover:bg-muted aria-pressed:border-primary/40 aria-pressed:bg-primary/10 aria-pressed:text-primary aria-disabled:cursor-not-allowed aria-disabled:opacity-55";

export default function SunStudyControls({ viewer, Cesium, longitude, latitude, projectId, buildingsAvailable, terrainAvailable, modelView = false }: {

  viewer: Viewer; Cesium: typeof import("cesium"); longitude: number; latitude: number; projectId?: number; buildingsAvailable: boolean; terrainAvailable: boolean; modelView?: boolean;

}) {

  const { rightControlsContainer, dockCenterContainer } = useWorkspaceMap();
  const baseId = useId();
  const panelContainer = rightControlsContainer?.closest(".workspace-map-viewport");
  const layers = useProjectStore((state) => state.layers);
  const underground = useProjectStore((state) => state.undergroundView);
  const groundOpacity = useProjectStore((state) => state.groundOpacity);
  const setTerrainReliefEnabled = useProjectStore((state) => state.setTerrainReliefEnabled);
  useEffect(() => {
    const controller = viewer.scene.screenSpaceCameraController;
    const freeOrbit = underground || groundOpacity < 0.999 || viewer.scene.globe.show === false;
    controller.minimumZoomDistance = freeOrbit ? 0.5 : 2;
    controller.maximumTiltAngle = undefined;
    const protectSurface = () => {
      if (viewer.isDestroyed()) return;
      const isModelOnly = viewer.scene.globe.show === false;
      const allowBelowSurface = underground || groundOpacity < 0.999 || isModelOnly;
      const position = viewer.camera.positionCartographic;
      const floor = cameraSurfaceFloor(viewer.scene.globe.getHeight(position), viewer.scene.verticalExaggeration, viewer.scene.verticalExaggerationRelativeHeight);
      if (viewer.canvas?.dataset) {
        viewer.canvas.dataset.cameraSurfaceMode = allowBelowSurface ? "free" : "surface";
        viewer.canvas.dataset.cameraHeight = String(position.height);
        viewer.canvas.dataset.cameraSurfaceFloor = String(floor);
        viewer.canvas.dataset.terrainSource = viewer.terrainProvider instanceof Cesium.EllipsoidTerrainProvider ? "ellipsoid-reference" : "loaded-terrain";
      }
      // Camera flights and terrain loading can bypass input-controller collisions.
      // Explicit underground / subsurface / isolated model inspection remains unrestricted.
      if (!allowBelowSurface && position.height < floor && Number.isFinite(floor)) {
        viewer.camera.setView({ destination: Cesium.Cartesian3.fromRadians(position.longitude, position.latitude, floor),
          orientation: { heading: viewer.camera.heading, pitch: viewer.camera.pitch, roll: viewer.camera.roll } });
        viewer.scene.requestRender();
      }
    };
    return viewer.scene.postUpdate.addEventListener(protectSurface);
  }, [viewer, Cesium, underground, groundOpacity]);
  const toggleLayer = useProjectStore((state) => state.toggleLayer);
  const terrainAnalysisMode = useProjectStore((state) => state.terrainAnalysisMode);
  const contourSpacingM = useProjectStore((state) => state.contourSpacingM);
  const setTerrainAnalysisMode = useProjectStore((state) => state.setTerrainAnalysisMode);
  const setContourSpacing = useProjectStore((state) => state.setContourSpacing);
  const excavateSiteBoundary = useProjectStore((state) => state.excavateSiteBoundary);
  const toggleExcavateSiteBoundary = useProjectStore((state) => state.toggleExcavateSiteBoundary);
  const hasBoundary = useProjectStore((state) => Boolean(state.drawnBoundary ?? state.project?.boundary_geojson));
  const hasAlignment = useProjectStore((state) => Boolean(state.drawnAlignment ?? state.project?.alignment_geojson));
  const showElevationProfile = useProjectStore((state) => state.showElevationProfile);
  const toggleElevationProfile = useProjectStore((state) => state.toggleElevationProfile);
  const earthworkSamples = useProjectStore((state) => state.earthworkSamples);
  const targetPadElevationM = useProjectStore((state) => state.targetPadElevationM);
  const setTargetPadElevationM = useProjectStore((state) => state.setTargetPadElevationM);
  const waterLevelEnabled = useProjectStore((state) => state.waterLevelEnabled);
  const toggleWaterLevel = useProjectStore((state) => state.toggleWaterLevel);
  const waterLevelM = useProjectStore((state) => state.waterLevelM);
  const setWaterLevelM = useProjectStore((state) => state.setWaterLevelM);
  const surveyBenchmarks = useProjectStore((state) => state.surveyBenchmarks);
  const setSurveyBenchmarks = useProjectStore((state) => state.setSurveyBenchmarks);
  const cutFill = earthworkSamples && targetPadElevationM !== null
    ? computeCutFill(earthworkSamples.elevationsM, earthworkSamples.cellAreaM2, targetPadElevationM)
    : null;
  const { open, toggle, dismiss, panelProps, triggerProps } = useWorkspacePanel("scene", true);

  useEffect(() => {
    window.addEventListener("geoai:open-scene-controls", toggle);
    return () => window.removeEventListener("geoai:open-scene-controls", toggle);
  }, [toggle]);

  const [preferences, setPreferences] = useState<EngineeringMapPreferences>(() => ({ preset: "REALISTIC", quality: "BALANCED", shadows: "BALANCED", utc: new Date().toISOString(), timeZone: Intl.DateTimeFormat().resolvedOptions().timeZone }));
  const sunEnabled = preferences.shadows !== "OFF";

  const [ready, setReady] = useState(!projectId);

  const [, setSaveStatus] = useState(projectId ? "Loading settings…" : "Session settings");
  const [retry, setRetry] = useState(0);
  const [error, setError] = useState<string | null>(null);


  const surveyInput = useRef<HTMLInputElement>(null);
  const profileStatus = !hasAlignment ? "Add an alignment first" : showElevationProfile ? "On" : "Off";
  const floodStatus = waterLevelEnabled ? `${waterLevelM.toFixed(1)} m` : "Off";

  const preferencesEdited = useRef(false);

  useEffect(() => {

    if (!projectId) return;

    let cancelled = false;

    api.get<{ preferences: EngineeringMapPreferences | null }>(`/api/projects/${projectId}/engineering/map-preferences`).then((result) => {

      if (!cancelled && result.preferences && !preferencesEdited.current) { setPreferences({ ...result.preferences, preset: "REALISTIC" }); }

      if (!cancelled) { setReady(true); setSaveStatus("Project settings loaded"); }

    }).catch((reason) => { if (!cancelled) setError(formatApiErrorMessage(reason)); });

    return () => { cancelled = true; };

  }, [projectId, retry]);

  useEffect(() => {

    if (!ready || !projectId || !preferencesEdited.current) return;

    let cancelled = false;
    const timer = setTimeout(() => {
      setSaveStatus("Saving…");
      void api.put(`/api/projects/${projectId}/engineering/map-preferences`, preferences).then(() => {
        if (!cancelled) { setSaveStatus("Saved to project"); setError(null); }
      }).catch((reason) => { if (!cancelled) { setError(formatApiErrorMessage(reason)); setSaveStatus("Changes not saved"); } });
    }, 750);

    return () => { cancelled = true; clearTimeout(timer); };

  }, [preferences, projectId, ready, retry]);

  useEffect(() => {

    if (viewer.isDestroyed()) return;

    viewer.clock.shouldAnimate = false;
    if (sunEnabled) viewer.clock.currentTime = Cesium.JulianDate.fromIso8601(preferences.utc);
    viewer.scene.requestRender();

  }, [sunEnabled, preferences.utc, viewer, Cesium]);

  useEffect(() => {
    if (viewer.isDestroyed()) return;
    const scene = viewer.scene;
    const solarLighting = sunEnabled && !modelView;
    scene.globe.enableLighting = solarLighting && !underground && groundOpacity >= 1;
    if (scene.sun) scene.sun.show = solarLighting;
    if (scene.moon) scene.moon.show = solarLighting;
    if (solarLighting) {
      scene.light = new Cesium.SunLight();
    } else {
      // Keep 3D geometry legible with a fixed light independent of the clock.
      const direction = modelView
        ? new Cesium.Cartesian3(-0.45, -0.35, -0.82)
        : Cesium.Cartesian3.negate(Cesium.Cartesian3.fromDegrees(longitude, latitude), new Cesium.Cartesian3());
      scene.light = new Cesium.DirectionalLight({
        direction: Cesium.Cartesian3.normalize(direction, direction),
        color: Cesium.Color.WHITE,
        intensity: modelView ? 2.1 : 1,
      });
    }
    scene.requestRender();
  }, [viewer, Cesium, sunEnabled, modelView, underground, groundOpacity, longitude, latitude]);

  useEffect(() => {

    if (viewer.isDestroyed()) return;

    setTerrainReliefEnabled(sunEnabled);

    const applyImageryStyle = () => {
      for (let index = 0; index < viewer.imageryLayers.length; index++) {
        const layer = viewer.imageryLayers.get(index);
        layer.saturation = 1;
        layer.brightness = 1;
      }
      viewer.scene.requestRender();
    };
    applyImageryStyle();
    const removeImageryListener = viewer.imageryLayers.layerAdded.addEventListener(applyImageryStyle);



    if (viewer.canvas?.dataset) viewer.canvas.dataset.sunShadows = preferences.shadows;
    viewer.shadows = sunEnabled;
    viewer.terrainShadows = sunEnabled ? Cesium.ShadowMode.ENABLED : Cesium.ShadowMode.DISABLED;
    viewer.shadowMap.softShadows = sunEnabled;
    viewer.shadowMap.size = preferences.shadows === "HIGH" ? 2048 : 1024;
    viewer.shadowMap.darkness = 0.38;

    // The editor graphics controller owns drawing-buffer size, globe LOD, and idle rendering.
    if (!viewer.canvas?.dataset?.graphicsQuality) {
      viewer.resolutionScale = preferences.quality === "PERFORMANCE" ? .75 : preferences.quality === "HIGH_DETAIL" ? 1.25 : 1;
      viewer.scene.requestRenderMode = preferences.quality === "PERFORMANCE";
      viewer.scene.globe.maximumScreenSpaceError = preferences.quality === "PERFORMANCE" ? 4 : preferences.quality === "HIGH_DETAIL" ? 1 : 2;
    }

    viewer.scene.requestRender();
    return () => removeImageryListener();

  }, [sunEnabled, preferences.shadows, preferences.quality, viewer, Cesium, setTerrainReliefEnabled]);

  useEffect(() => {
    const updateCameraDataset = () => {
      if (viewer.isDestroyed() || !viewer.camera || !viewer.scene.canvas?.dataset) return;
      const { positionCartographic, pitch, heading } = viewer.camera;
      viewer.scene.canvas.dataset.sceneCamera = JSON.stringify({
        lng: Cesium.Math.toDegrees(positionCartographic.longitude),
        lat: Cesium.Math.toDegrees(positionCartographic.latitude),
        height: positionCartographic.height,
        pitch,
        heading,
        globe: viewer.scene.globe.show,
      });
    };

    updateCameraDataset();
    return viewer.scene.postUpdate.addEventListener(updateCameraDataset);
  }, [viewer, Cesium]);

  const change = <K extends keyof EngineeringMapPreferences,>(key: K, value: EngineeringMapPreferences[K]) => {

    preferencesEdited.current = true;
    setSaveStatus(projectId ? "Unsaved changes" : "Session settings");

    setPreferences((current) => ({ ...current, [key]: value }));

  };

  function setTime(value: string) {
    if (!sunEnabled) return;
    try { change("utc", localDateTimeToUtc(value, preferences.timeZone)); setError(null); }
    catch (reason) { setError(formatApiErrorMessage(reason)); }
  }
  const displayTime = localDateTimeValue(preferences.utc, preferences.timeZone);
  const minute = Number(displayTime.slice(11, 13)) * 60 + Number(displayTime.slice(14, 16));
  const dockCardSlot = typeof document !== "undefined" ? document.getElementById("workspace-dock-card-slot") : null;
  const dockTrigger = dockCenterContainer?.querySelector("#workspace-scene-slot");
  const sceneTrigger = (
    <button
      type="button"
      {...triggerProps}
      aria-label="Map environment"
      title="Map environment"
      onClick={toggle}
      className="workspace-dock-panel-trigger relative flex size-7 items-center justify-center rounded-lg border border-border bg-background-secondary text-foreground-secondary transition-colors hover:bg-surface-active hover:text-primary"
    >
      <Sun className="size-3.5 shrink-0" aria-hidden="true" />
      <span className="workspace-dock-trigger-label hidden">Map environment</span>
    </button>
  );
  return <WorkspaceMapControl side="right" fallbackClassName="absolute right-3 top-3 z-30 w-max text-xs">
    {panelContainer && createPortal(<CameraGizmo viewer={viewer} Cesium={Cesium} longitude={longitude} latitude={latitude} />, panelContainer)}
    {dockTrigger ? createPortal(sceneTrigger, dockTrigger) : (!projectId || panelContainer) && sceneTrigger}
    {open && createPortal(<section {...panelProps} data-workspace-popup="scene" aria-label="Sun study" className={cn(
      "workspace-viewport-panel pointer-events-auto w-[316px] overflow-hidden rounded-xl border border-border bg-white/95 p-3 text-xs text-foreground shadow-xl backdrop-blur-md dark:bg-[#25272B]/95",
      !dockCardSlot && "fixed bottom-3 left-3 z-50",
    )}>
      <div className="workspace-viewport-panel-title mb-2 flex items-center justify-between border-b border-border pb-1.5">
        <div className="flex items-center gap-1.5">
          <Sun className="size-3.5 text-primary" />
          <h2 className="text-xs font-semibold text-foreground">Map environment</h2>
        </div>
        <button
          type="button"
          aria-label="Close sun study"
          onClick={dismiss}
          className="rounded-lg p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
        >
          <X className="size-3.5" />
        </button>
      </div>

      <div className="space-y-2">
        {error && (
          <div role="alert" className="flex items-center justify-between gap-2 rounded-lg border border-destructive/30 bg-destructive/10 px-2.5 py-1.5 text-[11px] text-destructive">
            <span className="truncate">{error}</span>
            <button type="button" className="shrink-0 font-semibold underline" onClick={() => { setError(null); setRetry((n) => n + 1); }}>Retry settings</button>
          </div>
        )}

        <section aria-labelledby="environment-layers" className="space-y-1">
          <h3 id="environment-layers" className="text-[11px] font-semibold">Map layers</h3>
          <div className="grid grid-cols-3 gap-1.5">
            {[
              {
                label: "Terrain elevation",
                caption: "Terrain",
                icon: Mountain,
                pressed: layers.terrain,
                status: !layers.terrain ? "Off" : terrainAvailable ? "Loaded" : "Loading",
                toggle: () => toggleLayer("terrain"),
              },
              {
                label: "Global 3D buildings",
                caption: "Buildings",
                icon: Building2,
                pressed: layers.tiles3d,
                status: !layers.tiles3d ? "Off"
                  : terrainAvailable ? (buildingsAvailable ? "Loaded" : "Loading")
                  : buildingsAvailable ? "Site footprints"
                  : "Terrain required for global buildings",
                toggle: () => toggleLayer("tiles3d"),
              },
              {
                label: "Excavate site boundary",
                caption: "Excavate",
                icon: Shovel,
                pressed: excavateSiteBoundary && hasBoundary,
                disabled: !hasBoundary,
                status: !hasBoundary ? "Draw a site boundary first" : excavateSiteBoundary ? "Active" : "Off",
                toggle: toggleExcavateSiteBoundary,
              },
            ].map(({ label, caption, icon: Icon, pressed, disabled, status, toggle }, idx) => (
              <button
                key={label}
                type="button"
                aria-label={label}
                aria-describedby={`${baseId}-layer-desc-${idx}`}
                aria-pressed={pressed}
                aria-disabled={disabled}
                title={`${label} - ${status}`}
                onClick={disabled ? undefined : toggle}
                className={toolButtonClassName}
              >
                <Icon className="size-4" aria-hidden="true" />
                {caption}
              </button>
            ))}
          </div>
          <div className="sr-only">
            <span id={`${baseId}-layer-desc-0`}>{!layers.terrain ? "Off" : terrainAvailable ? "Loaded" : "Loading"}</span>
            <span id={`${baseId}-layer-desc-1`}>
              {!layers.tiles3d
                ? "Off"
                : terrainAvailable
                  ? buildingsAvailable
                    ? "Loaded"
                    : "Loading"
                  : buildingsAvailable
                    ? "Site footprints"
                    : "Terrain required for global buildings"}
            </span>
            <span id={`${baseId}-layer-desc-2`}>
              {!hasBoundary ? "Draw a site boundary first" : excavateSiteBoundary ? "Active" : "Off"}
            </span>
          </div>
          <div role="group" aria-label="Terrain overlay" className="space-y-1">
            <p className="text-[10px] font-medium text-muted-foreground">Terrain overlay</p>
            <div className="grid grid-cols-4 gap-1.5">
              {([
                ["none", "Off", XCircle, "Turn off terrain overlays"],
                ["contours", "Contours", Layers, "Show elevation contours"],
                ["slope", "Slope", TriangleRight, "Show terrain steepness"],
                ["aspect", "Aspect", Compass, "Show the direction each slope faces"],
              ] as const).map(([mode, label, Icon, description]) => (
                <button
                  key={mode}
                  type="button"
                  aria-pressed={terrainAnalysisMode === mode}
                  aria-describedby={`${baseId}-overlay-desc-${mode}`}
                  title={description}
                  onClick={() => {
                    if (mode !== "none" && !layers.terrain) useProjectStore.getState().setLayers({ terrain: true });
                    setTerrainAnalysisMode(mode);
                  }}
                  className={toolButtonClassName}
                >
                  <Icon className="size-4" aria-hidden="true" />
                  {label}
                </button>
              ))}
            </div>
            <div className="sr-only">
              <span id={`${baseId}-overlay-desc-none`}>Turn off terrain overlays</span>
              <span id={`${baseId}-overlay-desc-contours`}>Show elevation contours</span>
              <span id={`${baseId}-overlay-desc-slope`}>Show terrain steepness</span>
              <span id={`${baseId}-overlay-desc-aspect`}>Show the direction each slope faces</span>
            </div>
            {terrainAnalysisMode === "contours" && (
              <div className="flex items-center gap-1">
                <span className="text-[10px] text-muted-foreground">Interval</span>
                {([1, 5, 10] as const).map((spacing) => (
                  <button
                    key={spacing}
                    type="button"
                    aria-pressed={contourSpacingM === spacing}
                    onClick={() => setContourSpacing(spacing)}
                    className={cn(
                      "flex-1 rounded-lg border px-2 py-0.5 text-[10px] font-medium transition-colors",
                      contourSpacingM === spacing ? "border-primary bg-primary/15 text-primary" : "border-border bg-white text-muted-foreground hover:text-foreground dark:bg-[#25272B]",
                    )}
                  >
                    {spacing} m
                  </button>
                ))}
              </div>
            )}
            {terrainAnalysisMode === "slope" && (
              <div className="flex items-center gap-2 text-[9px] text-muted-foreground">
                <span>0° Flat</span>
                <div className="h-1.5 flex-1 rounded-full bg-gradient-to-r from-[#10b981] via-[#f59e0b] to-[#ef4444]" />
                <span>45°+ Steep</span>
              </div>
            )}
            {terrainAnalysisMode === "aspect" && (
              <div className="flex items-center justify-between text-[9px] text-muted-foreground">
                <span className="flex items-center gap-1"><span className="inline-block size-2 rounded-full bg-[#3b82f6]" />N</span>
                <span className="flex items-center gap-1"><span className="inline-block size-2 rounded-full bg-[#10b981]" />E</span>
                <span className="flex items-center gap-1"><span className="inline-block size-2 rounded-full bg-[#f59e0b]" />S</span>
                <span className="flex items-center gap-1"><span className="inline-block size-2 rounded-full bg-[#8b5cf6]" />W</span>
              </div>
            )}
          </div>
        </section>

        <section aria-label="Sun" className="space-y-1 border-t border-border pt-1.5">
          <label className="flex cursor-pointer items-center justify-between gap-2 text-[11px] font-semibold">
            <span>Sun shadows</span>
            <input
              type="checkbox"
              className="environment-switch"
              checked={sunEnabled}
              onChange={(event) => change("shadows", event.target.checked ? "BALANCED" : "OFF")}
            />
          </label>
          <label className="block space-y-0.5">
            <div className="flex items-center justify-between text-[11px]">
              <span className="font-medium text-foreground">Time of day</span>
              <span className="font-mono text-primary">{displayTime.slice(11, 16)}</span>
            </div>
            <input
              aria-label="Sun time of day"
              aria-valuetext={displayTime.slice(11, 16)}
              type="range"
              min={0}
              max={1439}
              value={minute}
              disabled={!sunEnabled}
              onChange={(e) => {
                const n = Number(e.target.value);
                setTime(`${displayTime.slice(0, 10)}T${String(Math.floor(n / 60)).padStart(2, '0')}:${String(n % 60).padStart(2, '0')}`);
              }}
              className="h-1.5 w-full cursor-pointer accent-primary disabled:cursor-not-allowed disabled:opacity-50"
            />
            <div className="flex justify-between text-[9px] text-muted-foreground">
              <span>00:00</span>
              <span>12:00</span>
              <span>23:59</span>
            </div>
          </label>

        </section>

        <section aria-labelledby="environment-tools" className="space-y-1 border-t border-border pt-2">
          <div className="flex items-center justify-between">
            <h3 id="environment-tools" className="text-[11px] font-semibold">Site tools</h3>
            <a href="/settings/api-keys" className="text-[10px] font-medium text-primary hover:underline">Data settings</a>
          </div>
          <div className="grid grid-cols-3 gap-1.5">
            <button
              type="button"
              aria-label="Alignment elevation profile"
              aria-describedby={`${baseId}-profile-desc`}
              aria-pressed={hasAlignment && showElevationProfile}
              aria-disabled={!hasAlignment}
              title={`Elevation profile - ${profileStatus}`}
              onClick={hasAlignment ? toggleElevationProfile : undefined}
              className={toolButtonClassName}
            >
              <ChartNoAxesCombined className="size-4" aria-hidden="true" />
              Elevation profile
            </button>
            <button
              type="button"
              aria-label="Flood water level"
              aria-describedby={`${baseId}-flood-desc`}
              aria-pressed={waterLevelEnabled}
              title={`Flood water level - ${floodStatus}`}
              onClick={toggleWaterLevel}
              className={toolButtonClassName}
            >
              <Waves className="size-4" aria-hidden="true" />
              Flood level
            </button>
            <button
              type="button"
              aria-label="Import Survey CSV"
              title="Import Survey CSV"
              onClick={() => surveyInput.current?.click()}
              className={toolButtonClassName}
            >
              <Upload className="size-4" aria-hidden="true" />
              Import survey
            </button>
            <input
              ref={surveyInput}
              hidden
              type="file"
              accept=".csv,.txt"
              onChange={(event) => {
                const file = event.target.files?.[0];
                if (!file) return;
                void file.text().then((text) => setSurveyBenchmarks(parseSurveyCsv(text)));
                event.target.value = "";
              }}
            />
          </div>
          <div className="sr-only">
            <span id={`${baseId}-profile-desc`}>{profileStatus}</span>
            <span id={`${baseId}-flood-desc`}>{floodStatus}</span>
          </div>
          {waterLevelEnabled && (
            <div className="flex items-center gap-2 pt-0.5">
              <input
                type="range"
                min={-10}
                max={2000}
                step={0.5}
                aria-label="Water level slider"
                value={waterLevelM}
                onChange={(e) => setWaterLevelM(Number(e.target.value))}
                className="min-w-0 flex-1 accent-primary"
              />
              <input
                type="number"
                step={0.5}
                aria-label="Water level meters"
                value={waterLevelM}
                onChange={(e) => setWaterLevelM(Number(e.target.value) || 0)}
                className="w-16 rounded-lg border border-border bg-background px-1.5 py-0.5 text-[11px]"
              />
            </div>
          )}
          {cutFill && targetPadElevationM !== null && (
            <div className="space-y-1.5 border-t border-border/60 pt-2 text-[11px]">
              <div className="flex items-center justify-between gap-2">
                <span className="font-medium">Cut &amp; Fill · Pad (m)</span>
                <input
                  type="number"
                  step={0.5}
                  aria-label="Target pad elevation"
                  value={targetPadElevationM}
                  onChange={(e) => setTargetPadElevationM(Number(e.target.value))}
                  className="w-20 rounded-lg border border-border bg-background px-1.5 py-0.5 text-[11px]"
                />
              </div>
              <div className="grid grid-cols-3 gap-1 text-[10px]">
                <div className="rounded-lg bg-white px-1.5 py-1 dark:bg-[#25272B]"><span className="text-muted-foreground">Cut</span><strong className="block font-data">{Math.round(cutFill.cutM3).toLocaleString()} m³</strong></div>
                <div className="rounded-lg bg-white px-1.5 py-1 dark:bg-[#25272B]"><span className="text-muted-foreground">Fill</span><strong className="block font-data">{Math.round(cutFill.fillM3).toLocaleString()} m³</strong></div>
                <div className="rounded-lg bg-white px-1.5 py-1 dark:bg-[#25272B]"><span className="text-muted-foreground">Net</span><strong className="block font-data">{Math.round(cutFill.netM3).toLocaleString()} m³</strong></div>
              </div>
            </div>
          )}
          {surveyBenchmarks.length > 0 && (
            <button type="button" onClick={() => setSurveyBenchmarks([])} className="text-[10px] text-muted-foreground hover:text-foreground">
              Clear {surveyBenchmarks.length} pts
            </button>
          )}
        </section>
      </div>
    </section>, dockCardSlot ?? panelContainer ?? document.body)}
  </WorkspaceMapControl>;
}






