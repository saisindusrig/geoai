"use client";

/* eslint-disable react-hooks/immutability -- Cesium Viewer is an external imperative engine; effects intentionally update its clock and renderer. */

import { useEffect, useRef, useState } from "react";
import CameraGizmo from "./CameraGizmo";
import { createPortal } from "react-dom";
import { useWorkspaceMap } from "@/components/layout/WorkspaceMapContext";

import { Sun, X, Layers3, Activity, Globe2, Play, Pause, RotateCcw, Wrench } from "lucide-react";

import type { Viewer } from "cesium";

import { api, formatApiErrorMessage } from "@/lib/api";

import { useProjectStore } from "@/stores/projectStore";
import { computeCutFill } from "@/lib/geo/earthwork";
import { parseSurveyCsv } from "@/lib/geo/surveyCsv";
import { cameraSurfaceFloor } from "@/lib/camera-surface";
import { useWorkspacePanel } from "@/hooks/useWorkspacePanel";
import { cn } from "@/lib/utils";
import WorkspaceMapControl from "@/components/layout/WorkspaceMapControl";

import { localDateTimeToUtc, localDateTimeValue, sunAnglesFromEnu, scenePresetPreferences, type ScenePreset, type EngineeringMapPreferences } from "@/lib/sun-study";



export default function SunStudyControls({ viewer, Cesium, longitude, latitude, projectId, buildingsAvailable, terrainAvailable }: {

  viewer: Viewer; Cesium: typeof import("cesium"); longitude: number; latitude: number; projectId?: number; buildingsAvailable: boolean; terrainAvailable: boolean;

}) {

  const { rightControlsContainer } = useWorkspaceMap();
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
  const { open, close, toggle } = useWorkspacePanel("scene");
  const [tab, setTab] = useState("Scene");
  useEffect(() => {
    const onOtherOpen = (event: Event) => {
      const detail = (event as CustomEvent<string>).detail;
      if (detail !== "scene") close();
    };
    window.addEventListener("geoai:commandbar-popover-open", onOtherOpen as EventListener);
    return () => window.removeEventListener("geoai:commandbar-popover-open", onOtherOpen as EventListener);
  }, [close]);

  useEffect(() => {
    if (!open) return;
    const dismiss = (event: PointerEvent) => {
      if (!(event.target instanceof Element) || !event.target.closest('[data-workspace-popup="scene"], [aria-label="Scene / Sun study"]')) close();
    };
    document.addEventListener("pointerdown", dismiss);
    return () => document.removeEventListener("pointerdown", dismiss);
  }, [open, close]);
  useEffect(() => {
    const openControls = () => { setTab("Scene"); toggle(); };
    const onOtherOpen = (event: Event) => {
      const detail = (event as CustomEvent<string>).detail;
      if (detail !== "scene") close();
    };
    window.addEventListener("geoai:open-scene-controls", openControls);
    window.addEventListener("geoai:commandbar-popover-open", onOtherOpen as EventListener);
    return () => {
      window.removeEventListener("geoai:open-scene-controls", openControls);
      window.removeEventListener("geoai:commandbar-popover-open", onOtherOpen as EventListener);
    };
  }, [toggle, close]);

  const [preferences, setPreferences] = useState<EngineeringMapPreferences>(() => ({ preset: "ENGINEERING", quality: "BALANCED", shadows: "OFF", utc: new Date().toISOString(), timeZone: Intl.DateTimeFormat().resolvedOptions().timeZone }));

  const [ready, setReady] = useState(!projectId);

  const [, setSaveStatus] = useState(projectId ? "Loading settings…" : "Session settings");
  const [retry, setRetry] = useState(0);
  const [playing, setPlaying] = useState(false);

  const [speed, setSpeed] = useState(60);

  const [error, setError] = useState<string | null>(null);

  const [readout, setReadout] = useState<{ azimuth: number; elevation: number; local: string; utc: string } | null>(null);

  const [zoneDraft, setZoneDraft] = useState(preferences.timeZone);

  const preferencesEdited = useRef(false);

  useEffect(() => {

    if (!projectId) return;

    let cancelled = false;

    api.get<{ preferences: EngineeringMapPreferences | null }>(`/api/projects/${projectId}/engineering/map-preferences`).then((result) => {

      if (!cancelled && result.preferences && !preferencesEdited.current) { setPreferences(result.preferences); setZoneDraft(result.preferences.timeZone); }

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

    viewer.clock.currentTime = Cesium.JulianDate.fromIso8601(preferences.utc);

    viewer.clock.clockStep = Cesium.ClockStep.SYSTEM_CLOCK_MULTIPLIER;
    viewer.scene.requestRender();

  }, [preferences.utc, viewer, Cesium]);

  useEffect(() => {

    if (viewer.isDestroyed()) return;

    viewer.scene.globe.enableLighting = preferences.preset !== "SURVEY_QA";
    setTerrainReliefEnabled(preferences.preset === "SUN_STUDY" || preferences.preset === "REALISTIC");

    const applyImageryStyle = () => {
      for (let index = 0; index < viewer.imageryLayers.length; index++) {
        const layer = viewer.imageryLayers.get(index);
        layer.saturation = preferences.preset === "ENGINEERING" ? .45 : 1;
        layer.brightness = preferences.preset === "ENGINEERING" ? .85 : 1;
      }
      viewer.scene.requestRender();
    };
    applyImageryStyle();
    const removeImageryListener = viewer.imageryLayers.layerAdded.addEventListener(applyImageryStyle);



    if (!viewer.canvas?.dataset?.graphicsQuality || preferences.shadows !== "OFF") {
      viewer.shadows = preferences.shadows !== "OFF";

      viewer.terrainShadows = preferences.shadows === "OFF" ? Cesium.ShadowMode.DISABLED : Cesium.ShadowMode.ENABLED;

      viewer.shadowMap.softShadows = preferences.shadows !== "OFF";

      viewer.shadowMap.size = preferences.shadows === "HIGH" ? 2048 : 1024;
      viewer.shadowMap.darkness = 0.38;
    }

    // The editor graphics controller owns drawing-buffer size, globe LOD, and idle rendering.
    if (!viewer.canvas?.dataset?.graphicsQuality) {
      viewer.resolutionScale = preferences.quality === "PERFORMANCE" ? .75 : preferences.quality === "HIGH_DETAIL" ? 1.25 : 1;
      viewer.scene.requestRenderMode = preferences.quality === "PERFORMANCE";
      viewer.scene.globe.maximumScreenSpaceError = preferences.quality === "PERFORMANCE" ? 4 : preferences.quality === "HIGH_DETAIL" ? 1 : 2;
    }

    viewer.scene.requestRender();
    return () => removeImageryListener();

  }, [preferences.preset, preferences.shadows, preferences.quality, viewer, Cesium, setTerrainReliefEnabled]);

  useEffect(() => {

    if (viewer.isDestroyed()) return;

    viewer.clock.shouldAnimate = playing;

    viewer.clock.multiplier = speed;
    viewer.scene.requestRender();

    return () => { if (!viewer.isDestroyed()) viewer.clock.shouldAnimate = false; };

  }, [playing, speed, viewer]);

  useEffect(() => {

    const update = () => {

      if (viewer.isDestroyed()) return;

      const time = viewer.clock.currentTime;

      const sun = Cesium.Simon1994PlanetaryPositions.computeSunPositionInEarthInertialFrame(time);

      const rotation = Cesium.Transforms.computeIcrfToCentralBodyFixedMatrix(time);

      if (!rotation) return;

      const fixed = Cesium.Matrix3.multiplyByVector(rotation, sun, new Cesium.Cartesian3());

      const origin = Cesium.Cartesian3.fromDegrees(longitude, latitude);

      const enu = Cesium.Matrix4.inverseTransformation(Cesium.Transforms.eastNorthUpToFixedFrame(origin), new Cesium.Matrix4());

      const local = Cesium.Matrix4.multiplyByPoint(enu, fixed, new Cesium.Cartesian3());

      const angles = sunAnglesFromEnu(local.x, local.y, local.z);

      viewer.scene.canvas.dataset.sceneCamera = JSON.stringify({ lng: Cesium.Math.toDegrees(viewer.camera.positionCartographic.longitude), lat: Cesium.Math.toDegrees(viewer.camera.positionCartographic.latitude), height: viewer.camera.positionCartographic.height, pitch: viewer.camera.pitch, heading: viewer.camera.heading, globe: viewer.scene.globe.show });

      setReadout({ ...angles, utc: Cesium.JulianDate.toIso8601(time), local: new Intl.DateTimeFormat("en-GB", { timeZone: preferences.timeZone, dateStyle: "medium", timeStyle: "medium" }).format(Cesium.JulianDate.toDate(time)) });

      viewer.scene.requestRender();

    };

    update(); const timer = setInterval(update, 1000);

    return () => clearInterval(timer);

  }, [viewer, Cesium, longitude, latitude, preferences.timeZone, preferences.utc]);

  const change = <K extends keyof EngineeringMapPreferences,>(key: K, value: EngineeringMapPreferences[K]) => {

    preferencesEdited.current = true;
    setSaveStatus(projectId ? "Unsaved changes" : "Session settings");

    setPreferences((current) => ({ ...current, [key]: value }));

  };

  function selectPreset(preset: ScenePreset) {
    preferencesEdited.current = true;
    setSaveStatus(projectId ? "Unsaved changes" : "Session settings");
    setPreferences((current) => scenePresetPreferences(current, preset));
    if (preset === "SUN_STUDY") setTab("Sun");
  }
  function setTime(value: string) {
    try { change("utc", localDateTimeToUtc(value, preferences.timeZone)); setPlaying(false); setError(null); }
    catch (reason) { setError(formatApiErrorMessage(reason)); }
  }
  const displayTime = localDateTimeValue(playing && readout ? readout.utc : preferences.utc, preferences.timeZone);
  const minute = Number(displayTime.slice(11, 13)) * 60 + Number(displayTime.slice(14, 16));
  const dockCardSlot = typeof document !== "undefined" ? document.getElementById("workspace-dock-card-slot") : null;
  return <WorkspaceMapControl side="right" fallbackClassName="absolute right-3 top-3 z-30 w-max text-xs">
    {panelContainer && createPortal(<CameraGizmo viewer={viewer} Cesium={Cesium} longitude={longitude} latitude={latitude} />, panelContainer)}
    {!projectId && <button className="flex items-center gap-2 rounded-full border border-white/15 bg-background/90 px-4 py-2.5 font-medium shadow-lg" onClick={toggle} aria-expanded={open}><Sun className="size-4 text-primary" />Scene / Sun study</button>}
    {open && createPortal(<section data-workspace-popup="scene" aria-label="Sun study" className={`pointer-events-auto w-[316px] overflow-hidden rounded-xl border border-border bg-white/95 p-3 text-xs text-foreground shadow-xl backdrop-blur-md ${dockCardSlot ? "" : "fixed bottom-3 left-3 z-50"}`}>
      <div className="mb-2 flex items-center justify-between border-b border-border pb-1.5">
        <div className="flex items-center gap-1.5">
          <Sun className="size-3.5 text-primary" />
          <h2 className="text-xs font-semibold text-foreground">Scene &amp; sunlight</h2>
        </div>
        <button
          type="button"
          aria-label="Close sun study"
          onClick={close}
          className="rounded-lg p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
        >
          <X className="size-3.5" />
        </button>
      </div>

      <div role="tablist" aria-label="Environment controls" className="mb-2 grid grid-cols-3 gap-1 rounded-lg bg-muted/70 p-0.5">
        {([["Scene", Layers3], ["Sun", Sun], ["Tools", Wrench]] as const).map(([name, Icon]) => (
          <button
            key={name}
            type="button"
            role="tab"
            aria-selected={tab === name}
            onClick={() => setTab(name)}
            className={cn(
              "flex items-center justify-center gap-1 rounded-lg px-2 py-1 text-[11px] font-medium transition-colors",
              tab === name ? "bg-white text-foreground shadow-sm" : "text-muted-foreground hover:text-foreground",
            )}
          >
            <Icon className="size-3" />
            <span>{name}</span>
          </button>
        ))}
      </div>

      <div className="space-y-2">
        {error && (
          <div role="alert" className="flex items-center justify-between gap-2 rounded-lg border border-destructive/30 bg-destructive/10 px-2.5 py-1.5 text-[11px] text-destructive">
            <span className="truncate">{error}</span>
            <button type="button" className="shrink-0 font-semibold underline" onClick={() => { setError(null); setRetry((n) => n + 1); }}>Retry settings</button>
          </div>
        )}

        {tab === "Scene" && <>
          <div className="grid grid-cols-2 gap-1.5">
            {([["ENGINEERING", "Engineering", Activity], ["REALISTIC", "Realistic", Globe2]] as const).map(([value, title, Icon]) => (
              <button
                key={value}
                type="button"
                aria-pressed={preferences.preset === value}
                onClick={() => selectPreset(value)}
                className={cn(
                  "flex items-center justify-center gap-1.5 rounded-lg border px-2 py-1.5 text-[11px] font-medium transition-colors",
                  preferences.preset === value
                    ? "border-primary bg-primary/10 text-primary"
                    : "border-border bg-white text-foreground hover:bg-muted/50",
                )}
              >
                <Icon className="size-3.5 shrink-0" />
                <span>{title}</span>
              </button>
            ))}
          </div>

          <div className="rounded-lg border border-border bg-muted/30 p-2 space-y-1.5">
            <p className="text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">Map layers</p>
            {([['terrain', 'Terrain elevation'], ['tiles3d', 'Global 3D buildings']] as const).map(([key, label]) => {
              const statusText = key === 'terrain'
                ? (!layers.terrain ? 'Off' : terrainAvailable ? 'Loaded' : 'Loading')
                : (!layers.tiles3d ? 'Off' : !layers.terrain ? 'No terrain' : buildingsAvailable ? 'Loaded' : 'Loading');
              return (
                <label className="flex cursor-pointer items-center justify-between gap-2 text-[11px]" key={key}>
                  <span className="font-medium text-foreground">{label}</span>
                  <span className="flex items-center gap-2">
                    <span className="text-[10px] text-muted-foreground">{statusText}</span>
                    <input
                      type="checkbox"
                      aria-label={label}
                      checked={layers[key]}
                      onChange={() => { if (key === "tiles3d" && !layers.tiles3d) useProjectStore.getState().setLayers({ terrain: true }); toggleLayer(key); }}
                      className="accent-primary"
                    />
                  </span>
                </label>
              );
            })}
            <label className="flex cursor-pointer items-center justify-between gap-2 text-[11px]">
              <span className="font-medium text-foreground">Excavate site boundary</span>
              <span className="flex items-center gap-2">
                <span className="text-[10px] text-muted-foreground">{!hasBoundary ? 'No boundary' : excavateSiteBoundary ? 'Active' : 'Off'}</span>
                <input type="checkbox" aria-label="Excavate site boundary" disabled={!hasBoundary} checked={excavateSiteBoundary && hasBoundary} onChange={toggleExcavateSiteBoundary} className="accent-primary" />
              </span>
            </label>
          </div>

          <div className="rounded-lg border border-border bg-muted/30 p-2 space-y-1.5">
            <p className="text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">Terrain analysis</p>
            <div className="grid grid-cols-4 gap-1">
              {([["none", "Off"], ["contours", "Contours"], ["slope", "Slope"], ["aspect", "Aspect"]] as const).map(([mode, label]) => (
                <button
                  key={mode}
                  type="button"
                  aria-pressed={terrainAnalysisMode === mode}
                  onClick={() => {
                    if (mode !== "none" && !layers.terrain) useProjectStore.getState().setLayers({ terrain: true });
                    setTerrainAnalysisMode(mode);
                  }}
                  className={cn(
                    "rounded-lg border px-1.5 py-1 text-[10px] font-medium transition-colors",
                    terrainAnalysisMode === mode ? "border-primary bg-primary/15 text-primary" : "border-border bg-white text-muted-foreground hover:text-foreground",
                  )}
                >
                  {label}
                </button>
              ))}
            </div>
            {terrainAnalysisMode === "contours" && (
              <div className="flex items-center gap-1">
                {([1, 5, 10] as const).map((spacing) => (
                  <button
                    key={spacing}
                    type="button"
                    aria-pressed={contourSpacingM === spacing}
                    onClick={() => setContourSpacing(spacing)}
                    className={cn(
                      "flex-1 rounded-lg border px-2 py-0.5 text-[10px] font-medium transition-colors",
                      contourSpacingM === spacing ? "border-primary bg-primary/15 text-primary" : "border-border bg-white text-muted-foreground hover:text-foreground",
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
        </>}

        {tab === "Sun" && <>
          <div className="rounded-lg border border-border bg-muted/30 px-2.5 py-1.5">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-baseline gap-2.5 font-mono text-xs">
                <span><span className="text-[10px] font-sans text-muted-foreground">Elev </span><strong className="text-foreground">{readout ? `${readout.elevation.toFixed(1)}°` : "—"}</strong></span>
                <span><span className="text-[10px] font-sans text-muted-foreground">Az </span><strong className="text-foreground">{readout ? `${readout.azimuth.toFixed(1)}°` : "—"}</strong></span>
              </div>
              <span className={cn(
                "rounded-full px-1.5 py-0.5 text-[9px] font-semibold",
                !readout
                  ? "bg-muted text-muted-foreground"
                  : readout.elevation > 0
                    ? "bg-emerald-500/15 text-emerald-700"
                    : "bg-slate-500/15 text-slate-600",
              )}>
                {!readout ? "…" : readout.elevation > 0 ? "Daylight" : "Below horizon"}
              </span>
            </div>
            <div className="mt-0.5 text-[10px] text-muted-foreground">{readout?.local ?? "Calculating sun position…"}</div>
          </div>

          {preferences.shadows === "OFF" ? (
            <button
              type="button"
              onClick={() => selectPreset("SUN_STUDY")}
              className="flex w-full items-center justify-center gap-1.5 rounded-lg border border-primary/30 bg-primary/10 px-2.5 py-1.5 text-[11px] font-medium text-primary transition-colors hover:bg-primary/15"
            >
              <Sun className="size-3.5" />
              <span>Enable sun lighting &amp; shadows</span>
            </button>
          ) : (
            <button
              type="button"
              onClick={() => {
                setPlaying(false);
                selectPreset("ENGINEERING");
                setTab("Sun");
              }}
              className="flex w-full items-center justify-center gap-1.5 rounded-lg border border-border bg-white px-2.5 py-1 text-[11px] font-medium text-foreground transition-colors hover:bg-muted"
            >
              <Sun className="size-3 text-primary" />
              <span>Sun shadows: On · Turn off</span>
            </button>
          )}

          <div className="grid grid-cols-4 gap-1">
            {([["06:30", "Dawn"], ["09:00", "9 AM"], ["12:00", "Noon"], ["17:00", "Golden"]] as const).map(([hhmm, label]) => (
              <button
                key={hhmm}
                type="button"
                onClick={() => setTime(`${displayTime.slice(0, 10)}T${hhmm}`)}
                className={cn(
                  "rounded-lg border px-1.5 py-1 text-[10px] font-medium transition-colors",
                  displayTime.slice(11, 16) === hhmm
                    ? "border-primary bg-primary/15 text-primary"
                    : "border-border bg-white text-muted-foreground hover:text-foreground",
                )}
              >
                {label}
              </button>
            ))}
          </div>

          <label className="block space-y-0.5">
            <div className="flex items-center justify-between text-[11px]">
              <span className="font-medium text-foreground">Time of day</span>
              <span className="font-mono font-semibold text-primary">{displayTime.slice(11)}</span>
            </div>
            <input
              aria-label="Sun time of day"
              type="range"
              min={0}
              max={1439}
              value={minute}
              onChange={(e) => {
                const n = Number(e.target.value);
                setTime(`${displayTime.slice(0, 10)}T${String(Math.floor(n / 60)).padStart(2, '0')}:${String(n % 60).padStart(2, '0')}`);
              }}
              className="h-1.5 w-full cursor-pointer accent-primary"
            />
            <div className="flex justify-between text-[9px] text-muted-foreground">
              <span>00:00</span>
              <span>12:00</span>
              <span>23:59</span>
            </div>
          </label>

          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => {
                if (playing) {
                  change("utc", Cesium.JulianDate.toIso8601(viewer.clock.currentTime));
                  setPlaying(false);
                } else {
                  selectPreset("SUN_STUDY");
                  setPlaying(true);
                }
              }}
              className="flex h-7 flex-1 items-center justify-center gap-1.5 rounded-lg bg-primary px-2.5 text-[11px] font-medium text-primary-foreground hover:bg-primary/90"
            >
              {playing ? <Pause className="size-3" /> : <Play className="size-3" />}
              <span>{playing ? "Pause" : "Play day"}</span>
            </button>
            <button
              type="button"
              onClick={() => { change("utc", new Date().toISOString()); setPlaying(false); }}
              className="flex h-7 items-center gap-1 rounded-lg border border-border bg-white px-2.5 text-[11px] font-medium text-foreground hover:bg-muted"
            >
              <RotateCcw className="size-3" />
              <span>Now</span>
            </button>
            <select
              aria-label="Sun playback speed"
              className="h-7 rounded-lg border border-border bg-white px-2 py-0 text-[11px] leading-none font-medium text-foreground"
              value={speed}
              onChange={(e) => setSpeed(Number(e.target.value))}
            >
              {[1, 60, 600, 3600].map((s) => <option key={s} value={s}>{s}×</option>)}
            </select>
          </div>

          <details className="rounded-lg border border-border bg-muted/20 px-2.5 py-1">
            <summary className="cursor-pointer list-none text-[10px] font-medium text-muted-foreground hover:text-foreground">
              Date &amp; timezone ({preferences.timeZone})
            </summary>
            <div className="mt-1.5 space-y-1.5 border-t border-border/60 pt-1.5">
              <label className="block space-y-0.5">
                <span className="text-[10px] text-muted-foreground">Local date &amp; time</span>
                <input
                  aria-label="Sun local date and time"
                  type="datetime-local"
                  className="w-full rounded-lg border border-border bg-white px-2 py-1 text-[11px] text-foreground"
                  value={displayTime}
                  onChange={(e) => setTime(e.target.value)}
                />
              </label>
              <label className="block space-y-0.5">
                <span className="text-[10px] text-muted-foreground">Timezone</span>
                <input
                  aria-label="Sun timezone"
                  className="w-full rounded-lg border border-border bg-white px-2 py-1 text-[11px] text-foreground"
                  value={zoneDraft}
                  onChange={(e) => setZoneDraft(e.target.value)}
                  onBlur={() => {
                    try {
                      new Intl.DateTimeFormat("en", { timeZone: zoneDraft });
                      change("timeZone", zoneDraft);
                      setError(null);
                    } catch {
                      setError("Enter a timezone such as Asia/Kolkata or Europe/London.");
                    }
                  }}
                />
              </label>
              <label className="block space-y-0.5">
                <span className="text-[10px] text-muted-foreground">UTC reference time</span>
                <input
                  aria-label="Sun UTC time"
                  type="text"
                  readOnly
                  className="w-full rounded-lg border border-border bg-muted/40 px-2 py-1 font-mono text-[10px] text-muted-foreground"
                  value={playing && readout ? readout.utc : preferences.utc}
                />
              </label>
            </div>
          </details>
        </>}

        {tab === "Tools" && <>
          <div className="rounded-lg border border-border bg-muted/30 p-2.5 space-y-2">
            <div className="flex items-center justify-between">
              <p className="text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">Engineering tools</p>
              <a href="/settings/api-keys" className="text-[10px] font-medium text-primary hover:underline">World data</a>
            </div>
            <label className="flex cursor-pointer items-center justify-between gap-2 text-[11px]">
              <span className="font-medium text-foreground">Alignment elevation profile</span>
              <span className="flex items-center gap-2">
                <span className="text-[10px] text-muted-foreground">{hasAlignment ? (showElevationProfile ? "On" : "Off") : "No alignment"}</span>
                <input type="checkbox" aria-label="Alignment elevation profile" disabled={!hasAlignment} checked={showElevationProfile && hasAlignment} onChange={toggleElevationProfile} className="accent-primary" />
              </span>
            </label>
            <label className="flex cursor-pointer items-center justify-between gap-2 text-[11px]">
              <span className="font-medium text-foreground">Flood / water level</span>
              <span className="flex items-center gap-2">
                <span className="text-[10px] text-muted-foreground">{waterLevelEnabled ? `${waterLevelM.toFixed(1)} m` : "Off"}</span>
                <input type="checkbox" aria-label="Flood water level" checked={waterLevelEnabled} onChange={toggleWaterLevel} className="accent-primary" />
              </span>
            </label>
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
                  <div className="rounded-lg bg-white px-1.5 py-1"><span className="text-muted-foreground">Cut</span><strong className="block font-data">{Math.round(cutFill.cutM3).toLocaleString()} m³</strong></div>
                  <div className="rounded-lg bg-white px-1.5 py-1"><span className="text-muted-foreground">Fill</span><strong className="block font-data">{Math.round(cutFill.fillM3).toLocaleString()} m³</strong></div>
                  <div className="rounded-lg bg-white px-1.5 py-1"><span className="text-muted-foreground">Net</span><strong className="block font-data">{Math.round(cutFill.netM3).toLocaleString()} m³</strong></div>
                </div>
              </div>
            )}
            <div className="flex items-center justify-between gap-2 border-t border-border/60 pt-2 text-[11px]">
              <label className="cursor-pointer font-medium text-primary hover:underline">
                Import Survey CSV
                <input
                  type="file"
                  accept=".csv,.txt"
                  className="sr-only"
                  onChange={(e) => {
                    const file = e.target.files?.[0];
                    if (!file) return;
                    void file.text().then((txt) => {
                      setSurveyBenchmarks(parseSurveyCsv(txt));
                    });
                    e.target.value = "";
                  }}
                />
              </label>
              {surveyBenchmarks.length > 0 && (
                <button type="button" onClick={() => setSurveyBenchmarks([])} className="text-[10px] text-muted-foreground hover:text-foreground">
                  Clear {surveyBenchmarks.length} pts
                </button>
              )}
            </div>
          </div>
        </>}
      </div>
    </section>, dockCardSlot ?? panelContainer ?? document.body)}
  </WorkspaceMapControl>;
}






