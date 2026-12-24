"use client";
import type { EditableModelEditor } from "@/hooks/useEditableModelEditor";
import DrawHud from "./DrawHud";
import { alignmentError, boundaryError } from "@/lib/boundary-validation";
import WorkspaceSearch from "@/components/map/WorkspaceSearch";
import { createPortal } from "react-dom";

import dynamic from "next/dynamic";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Compass, Crosshair, Globe, LocateFixed, ScanEye, SlidersHorizontal } from "lucide-react";
import SiteSuggestionsPanel from "@/components/map/SiteSuggestionsPanel";
import MapToolbarExtended from "@/components/map/MapToolbarExtended";
import Scene3DOverlay from "@/components/map/Scene3DOverlay";
import ElevationProfileChart from "@/components/map/ElevationProfileChart";
import CommandPalette from "@/components/layout/CommandPalette";
import { useWorkspaceMap } from "@/components/layout/WorkspaceMapContext";
import { Button } from "@/components/ui/button";
import MapToolbarToggle from "@/components/ui/map-toolbar-toggle";
import { Input } from "@/components/ui/input";
import { api, formatApiErrorMessage } from "@/lib/api";
import { toast } from "@/lib/toast";
import type {
  EditableModelDocument,
  GeoJSONFeature,
  GeoJSONGeometry,
  GeocodeMapContext,
  GeocodeResponse,
  GeocodeResult,
  Project,
  RenderedBasemapState,
  SiteAnalysis,
} from "@/lib/types";
import type { SiteSuggestion } from "@/lib/site-suggestions";
import { generateSiteSuggestions } from "@/lib/site-suggestions";
import { useProjectStore } from "@/stores/projectStore";
import type { Staged3DDiffSummary } from "@/stores/slices/draftWorkspaceSlice";
import { computeScaleBar, toUtm } from "@/lib/geo/utm";
import { basemapFor3d, type MapBasemap } from "@/lib/map-imagery";
import MapStyleToggle from "@/components/ui/map-style-toggle";
import { cn } from "@/lib/utils";

const CesiumView = dynamic(() => import("@/components/map/CesiumView"), { ssr: false });

export interface MapViewerAreaProps {
  project: Project;
  modelUrl?: string | null;
  excavationUrl?: string | null;
  onBoundaryDrawn?: (g: GeoJSONGeometry) => void;
  onAlignmentDrawn?: (g: GeoJSONGeometry) => void;
  onSaveSiteGeometry?: (patch: { boundary_geojson?: GeoJSONGeometry; alignment_geojson?: GeoJSONGeometry }) => Promise<void>;
  onLocationChange?: (lng: number, lat: number, name: string) => void | Promise<void>;
  onGenerate?: () => void;
  onAnalyze?: () => void;
  defaultView?: "2d" | "3d";
  showToolbar?: boolean;
  showSuggestionsPanel?: boolean;
  editor?: EditableModelEditor;
  editableModel?: EditableModelDocument | null;
  scenarioId?: number | null;
  modelRevisionId?: number;
  selectedComponentIds?: string[];
  onSelectComponent?: (id: string | null, additive?: boolean) => void;
  isDraftPreviewActive?: boolean;
  staged3dDiff?: Staged3DDiffSummary | null;
}

export default function MapViewerArea({
  project,
  modelUrl,
  excavationUrl,
  onBoundaryDrawn,
  onAlignmentDrawn,
  onSaveSiteGeometry,
  onLocationChange,
  onGenerate,
  onAnalyze,
  showToolbar = true,
  showSuggestionsPanel = true,
  editor,
  editableModel,
  scenarioId,
  modelRevisionId,
  selectedComponentIds = [],
  onSelectComponent,
  isDraftPreviewActive,
  staged3dDiff,
}: MapViewerAreaProps) {
  const projectLng = project.center_lng ?? 77.5946;
  const projectLat = project.center_lat ?? 12.9716;
  const projectLocationKey = `${project.id}:${projectLng}:${projectLat}:${project.location_name ?? ""}`;

  const view: "2d" | "3d" = "3d";
  const pendingGeometry = useProjectStore(state => state.pendingSave);
  const drawnBoundary = useProjectStore(state => state.drawnBoundary);
  const drawnAlignment = useProjectStore(state => state.drawnAlignment);
  const [basemap, setBasemap] = useState<MapBasemap>("satellite");
  const [presentationView, setPresentationView] = useState<"site" | "model">("site");
  useEffect(() => {
    const onPresentation = (event: Event) => {
      setPresentationView((event as CustomEvent<string>).detail === "model" ? "model" : "site");
    };
    window.addEventListener("geoai:presentation-view", onPresentation);
    return () => window.removeEventListener("geoai:presentation-view", onPresentation);
  }, []);
  const [searchDraft, setSearchDraft] = useState<string | null>(null);
  const [searching, setSearching] = useState(false);
  const [results, setResults] = useState<GeocodeResult[]>([]);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [searchFallbackNote, setSearchFallbackNote] = useState<string | null>(null);
  const [renderedBasemap, setRenderedBasemap] = useState<RenderedBasemapState>({
    provider: "osm",
    verifiedGoogleBasemap: false,
  });
  const searchAbortRef = useRef<AbortController | null>(null);
  const searchSeqRef = useRef(0);
  useEffect(() => {
    const onBasemap = (event: Event) => {
      const detail = (event as CustomEvent<RenderedBasemapState>).detail;
      if (!detail) return;
      setRenderedBasemap({
        provider: detail.provider === "google" && detail.verifiedGoogleBasemap ? "google" : detail.provider === "mapbox" ? "mapbox" : "osm",
        verifiedGoogleBasemap: Boolean(detail.verifiedGoogleBasemap),
        reason: detail.reason,
      });
    };
    window.addEventListener("geoai:rendered-basemap", onBasemap);
    return () => window.removeEventListener("geoai:rendered-basemap", onBasemap);
  }, []);
  const activeMapContext: GeocodeMapContext =
    renderedBasemap.verifiedGoogleBasemap && view === "3d" && presentationView === "site"
      ? "google"
      : renderedBasemap.provider === "mapbox"
        ? "mapbox"
        : "osm";
  const [trackedMapContext, setTrackedMapContext] = useState<GeocodeMapContext>(activeMapContext);
  if (activeMapContext !== trackedMapContext) {
    setTrackedMapContext(activeMapContext);
    setSearching(false);
    setResults([]);
    setSearchError(null);
    setSearchFallbackNote(null);
  }
  useEffect(() => {
    searchAbortRef.current?.abort();
    searchAbortRef.current = null;
    searchSeqRef.current++;
  }, [activeMapContext]);
  useEffect(() => () => {
    searchAbortRef.current?.abort();
    searchSeqRef.current++;
  }, []);
  const [mapCenterOverride, setMapCenterOverride] = useState<[number, number] | null>(null);
  const [locationSyncKey, setLocationSyncKey] = useState(projectLocationKey);
  const [analysis, setAnalysis] = useState<SiteAnalysis | null>(null);
  const [satelliteBrightness, setSatelliteBrightness] = useState(100);
  const [overlayOpacity, setOverlayOpacity] = useState(85);
  const [terrainExaggeration, setTerrainExaggeration] = useState(1);
  const {
    setSiteSuggestions,
    layers,
    surveyModeEnabled,
    engineeringLayerFeatures,
    surveyGcpFeatures,
    surveyLayers,
    undergroundView,
    toggleUndergroundView,
    mapRef,
    mapCursor,
    coordinateFormat,
    toggleCoordinateFormat,
    showElevationProfile,
  } = useProjectStore();
  const { focusMode, dockLeftContainer } = useWorkspaceMap();

  if (projectLocationKey !== locationSyncKey) {
    setLocationSyncKey(projectLocationKey);
    setMapCenterOverride(null);
    setSearchDraft(null);
  }

  useEffect(() => {
    if (basemap === "terrain") {
      queueMicrotask(() => setBasemap("satellite"));
      useProjectStore.getState().setLayers({ satellite: true });
    }
  }, [basemap]);

  const activeBasemap: MapBasemap =
    layers.satellite && basemap === "satellite" ? "satellite" : basemap;

  const mapCenter: [number, number] = useMemo(
    () => mapCenterOverride ?? [projectLng, projectLat],
    [mapCenterOverride, projectLng, projectLat],
  );
  const search = searchDraft ?? project.location_name ?? "";

  useEffect(() => {
    if (project.status === "local") {
      queueMicrotask(() => setAnalysis(null));
      return;
    }
    let cancelled = false;
    api
      .getOptional<SiteAnalysis>(`/api/projects/${project.id}/site-analysis`)
      .then((data) => {
        if (!cancelled) setAnalysis(data);
      });
    return () => {
      cancelled = true;
    };
  }, [project.id, project.status]);

  const roadFeatures = useMemo(
    () => (analysis?.nearby_roads_json?.features ?? []) as GeoJSONFeature[],
    [analysis],
  );

  const buildingFeatures = useMemo(
    () => (analysis?.existing_buildings_json?.features ?? []) as GeoJSONFeature[],
    [analysis],
  );

  const waterFeatures = useMemo(() => {
    const raw = analysis?.raw_geojson?.features ?? [];
    return raw.filter(
      (f) => f.properties?.category === "waterway" || f.properties?.natural === "water",
    ) as GeoJSONFeature[];
  }, [analysis]);

  useEffect(() => {
    const onSaveProject = async (event: Event) => {
      if (useProjectStore.getState().geometrySaving) return;
      if (/^(draw|edit)-/.test(useProjectStore.getState().activeTool)) {
        useProjectStore.setState({ drawingError: "Finish drawing first, then confirm Save boundary or Save alignment." });
        return;
      }
      const { pendingSave, drawnBoundary, drawnAlignment } = useProjectStore.getState();
      const all = (event as CustomEvent<{ scope?: string }>).detail?.scope === "all";
      const boundaryDraft = all || pendingSave?.kind !== "alignment"
        ? drawnBoundary ?? (pendingSave?.kind === "boundary" ? pendingSave.geometry : null) : null;
      const alignmentDraft = all || pendingSave?.kind !== "boundary"
        ? drawnAlignment ?? (pendingSave?.kind === "alignment" ? pendingSave.geometry : null) : null;
      try {
        if (boundaryDraft) {
          const error = boundaryError(boundaryDraft);
          if (error) { useProjectStore.setState({ drawingError: error }); return; }
        }
        if (alignmentDraft) {
          const error = alignmentError(alignmentDraft);
          if (error) { useProjectStore.setState({ drawingError: error }); return; }
        }
        useProjectStore.setState({ geometrySaving: true, drawingError: null });
        if (boundaryDraft || alignmentDraft) {
          const body = {
            ...(boundaryDraft ? { boundary_geojson: boundaryDraft } : {}),
            ...(alignmentDraft ? { alignment_geojson: alignmentDraft } : {}),
          };
          if (onSaveSiteGeometry) await onSaveSiteGeometry(body);
          else if (boundaryDraft && !alignmentDraft && onBoundaryDrawn) await onBoundaryDrawn(boundaryDraft);
          else if (alignmentDraft && !boundaryDraft && onAlignmentDrawn) await onAlignmentDrawn(alignmentDraft);
          else await api.put(`/api/projects/${project.id}`, body);
          useProjectStore.setState(state => {
            if (state.project?.id !== project.id) return state;
            const remainingBoundary = boundaryDraft && state.drawnBoundary === drawnBoundary ? null : state.drawnBoundary;
            const remainingAlignment = alignmentDraft && state.drawnAlignment === drawnAlignment ? null : state.drawnAlignment;
            return {
              pendingSave: state.pendingSave !== pendingSave ? state.pendingSave :
                remainingBoundary ? { kind: "boundary", geometry: remainingBoundary } :
                  remainingAlignment ? { kind: "alignment", geometry: remainingAlignment } : null,
              drawnBoundary: remainingBoundary,
              drawnAlignment: remainingAlignment,
              siteHistoryUndo: [],
              siteHistoryRedo: [],
              project: {
                ...state.project,
                ...(boundaryDraft ? { boundary_geojson: boundaryDraft } : {}),
                ...(alignmentDraft ? { alignment_geojson: alignmentDraft } : {}),
              },
            };
          });
          toast("Project geometry saved", { variant: "success" });
          return;
        }
        const body: Record<string, unknown> = {};
        if (project.boundary_geojson) body.boundary_geojson = project.boundary_geojson;
        if (project.alignment_geojson) body.alignment_geojson = project.alignment_geojson;
        if (project.center_lat != null && project.center_lng != null) {
          body.center_lat = project.center_lat;
          body.center_lng = project.center_lng;
          if (project.location_name) body.location_name = project.location_name;
        }
        if (!Object.keys(body).length) {
          toast("Nothing to save", { variant: "default", description: "Draw a boundary or alignment first." });
          return;
        }
        await api.put(`/api/projects/${project.id}`, body);
        toast("Project saved", { variant: "success" });
      } catch (e) {
        const currentProject = useProjectStore.getState().project;
        if (!currentProject || currentProject.id === project.id) {
          const message = formatApiErrorMessage(e);
          useProjectStore.setState({ drawingError: `Could not save geometry: ${message}. Your draft is retained. Retry Save or continue editing.` });
          toast("Save failed", { variant: "error", description: message });
        }
      } finally {
        useProjectStore.setState(state => !state.project || state.project.id === project.id ? { geometrySaving: false } : state);
      }
    };
    window.addEventListener("geoai:save-project", onSaveProject);
    return () => window.removeEventListener("geoai:save-project", onSaveProject);
  }, [project, onBoundaryDrawn, onAlignmentDrawn, onSaveSiteGeometry]);

  useEffect(() => {
    if (!project.boundary_geojson && project.center_lng != null && project.center_lat != null) {
      api
        .post<{ suggestions: SiteSuggestion[] }>(`/api/projects/${project.id}/site-suggestions`, {
          lng: project.center_lng,
          lat: project.center_lat,
        })
        .then((res) => setSiteSuggestions(res.suggestions.slice(0, 6)))
        .catch(() => {
          const list = generateSiteSuggestions(
            project.center_lng!,
            project.center_lat!,
            project.project_type,
            roadFeatures,
          );
          setSiteSuggestions(list.slice(0, 6));
        });
    }
  }, [
    project.boundary_geojson,
    project.center_lng,
    project.center_lat,
    project.project_type,
    project.id,
    roadFeatures,
    setSiteSuggestions,
  ]);

  const doSearch = async () => {
    const trimmed = search.trim();
    if (trimmed.length < 2 || searching) return;
    searchAbortRef.current?.abort();
    const controller = new AbortController();
    searchAbortRef.current = controller;
    const seq = ++searchSeqRef.current;
    setSearching(true);
    setResults([]);
    setSearchError(null);
    setSearchFallbackNote(null);
    try {
      const data = await api.get<GeocodeResponse>(
        `/api/geocode?q=${encodeURIComponent(trimmed)}&map_context=${encodeURIComponent(activeMapContext)}`,
        controller.signal,
      );
      if (seq !== searchSeqRef.current || controller.signal.aborted) return;
      if (data.status === "UNAVAILABLE") {
        setSearchError(data.message || "Location search is unavailable. Enter coordinates or use map center.");
        return;
      }
      if (data.fallback_used && data.provider_used) {
        const reason = data.fallback_reason ? ` (${data.fallback_reason.replace(/_/g, " ")})` : "";
        setSearchFallbackNote(`Fallback active: ${data.provider_used}${reason}`);
      }
      setResults(data.results);
      if (!data.results.length) {
        setSearchError("No places found. Try a city, address or coordinates.");
      } else if (data.results.length === 1) {
        void pickResult(data.results[0]);
      }
    } catch (err) {
      if ((err as { name?: string })?.name === "AbortError" || controller.signal.aborted) return;
      if (seq === searchSeqRef.current) {
        setSearchError("Location search is unavailable. Enter coordinates or use map center.");
      }
    } finally {
      if (seq === searchSeqRef.current) {
        searchAbortRef.current = null;
        setSearching(false);
      }
    }
  };

  const pickResult = async (r: GeocodeResult) => {
    setSearchDraft(r.name);
    setResults([]);
    setMapCenterOverride([r.lng, r.lat]);
    await onLocationChange?.(r.lng, r.lat, r.name);
  };

  const handleBasemap = (mode: typeof basemap) => {
    if (view === "3d" && mode === "terrain") return;
    setBasemap(mode);
    useProjectStore.getState().setLayers({ satellite: mode === "satellite" });
  };


  const handleUseMapCenter = async () => {
    const viewport = mapRef?.getViewport?.();
    const center = viewport?.center ?? mapCenter;
    const name = `Map center ${center[1].toFixed(5)}, ${center[0].toFixed(5)}`;
    setSearchDraft(name);
    setMapCenterOverride(center);
    await onLocationChange?.(center[0], center[1], name);
  };

  const recenterHome = () => {
    if (mapRef?.flyHome) {
      mapRef.flyHome();
      return;
    }
    setMapCenterOverride([projectLng, projectLat]);
  };

  const applyBoundary = useCallback(
    async (s: SiteSuggestion) => {
      if (onSaveSiteGeometry) await onSaveSiteGeometry({ boundary_geojson: s.geometry });
      else await onBoundaryDrawn?.(s.geometry);
    },
    [onBoundaryDrawn, onSaveSiteGeometry],
  );

  const applyAlignment = useCallback(
    async (s: SiteSuggestion) => {
      if (onSaveSiteGeometry) await onSaveSiteGeometry({ alignment_geojson: s.geometry });
      else await onAlignmentDrawn?.(s.geometry);
    },
    [onAlignmentDrawn, onSaveSiteGeometry],
  );

  return (
    <div
      className={cn(
        "absolute inset-0 overflow-hidden map-viewport",
      )}
    >
      <CommandPalette projectId={project.id} onAnalyze={onAnalyze} onGenerate={onGenerate} />

      {showToolbar && (
        <div
          className={cn(
            "absolute z-20 top-3 flex flex-col gap-2 pointer-events-none",
            focusMode ? "left-14 right-3" : "left-3 right-3",
          )}
        >
          <div className="flex items-start gap-2">
            <div className="relative pointer-events-auto flex min-h-11 min-w-0 max-w-md flex-1 items-center gap-1 rounded-2xl border border-border bg-[rgba(5,7,10,0.72)] px-2 py-1.5 shadow-[0_18px_44px_rgba(0,0,0,0.34)] backdrop-blur-xl sm:max-w-lg">
              <LocateFixed className="h-4 w-4 shrink-0 text-accent" />
              <Input
                value={search}
                onChange={(e) => setSearchDraft(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && doSearch()}
                placeholder="Search location…"
                aria-label="Search location"
                className="h-8 min-w-0 flex-1 border-0 bg-transparent text-xs text-foreground focus:ring-0"
              />
              <button
                type="button"
                onClick={() => void handleUseMapCenter()}
                className="hidden h-8 shrink-0 items-center gap-1 rounded-lg border border-border bg-white/[0.04] px-2 text-[10px] text-foreground-secondary hover:bg-surface-hover hover:text-foreground sm:flex"
                title="Use current map center"
              >
                <Crosshair className="h-3.5 w-3.5" />
                Center
              </button>
              <Button size="sm" className="h-8 shrink-0 px-2" onClick={doSearch} disabled={searching} aria-label={searching ? "Searching locations" : "Search locations"} aria-busy={searching}>
                <Globe className="h-3.5 w-3.5" />
              </Button>
              {(results.length > 0 || searchError) && (
                <ul className="absolute left-0 right-0 top-full z-30 mt-2 max-h-56 overflow-hidden overflow-y-auto rounded-xl border border-border bg-[rgba(11,17,28,0.98)] shadow-2xl backdrop-blur-xl">
                  <li>
                    <button
                      type="button"
                      onClick={() => void handleUseMapCenter()}
                      className="flex w-full items-center gap-2 border-b border-border px-3 py-2 text-left text-xs text-foreground-secondary hover:bg-primary/10"
                    >
                      <Crosshair className="h-3.5 w-3.5 text-accent" />
                      Use map center
                    </button>
                  </li>
                  {searchError && (
                    <li role="alert" className="border-b border-border px-3 py-2 text-xs text-destructive">
                      {searchError}
                    </li>
                  )}
                  {searchFallbackNote && (
                    <li className="border-b border-border bg-warning/10 px-3 py-1.5 text-[10px] text-warning-text">
                      {searchFallbackNote}
                    </li>
                  )}
                  {results.map((r, i) => (
                    <li key={i}>
                      <button
                        type="button"
                        onClick={() => pickResult(r)}
                        className="w-full border-b border-border px-3 py-2 text-left text-xs text-foreground-secondary last:border-0 hover:bg-primary/10"
                      >
                        {r.name}
                        <span className="ml-1 text-muted-foreground">
                          ({r.provider}
                          {r.accuracy_label ? ` · ${r.accuracy_label.toLowerCase().replace(/_/g, " ")}` : ""}
                          {r.readiness ? ` · ${r.readiness.toLowerCase()}` : ""}
                          {r.provider === "nominatim" ? " · © OSM" : ""})
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <div className="pointer-events-auto shrink-0">
              <MapStyleToggle
                value={view === "3d" ? basemapFor3d(activeBasemap) : activeBasemap}
                onChange={handleBasemap}
                view={view}
                compact
              />
            </div>

            {view === "3d" && (
              <div className="pointer-events-auto flex shrink-0 items-center gap-1">
                <MapToolbarToggle
                  label="Transparent"
                  icon={ScanEye}
                  active={undergroundView}
                  onChange={() => toggleUndergroundView()}
                  title={
                    undergroundView
                      ? "Turn off transparent ground (opaque terrain)"
                      : "Turn on transparent ground (see underground)"
                  }
                />
              </div>
            )}

            <div className="pointer-events-auto panel-glass flex shrink-0 items-center gap-0.5 rounded-md px-1 py-1">
              <MapToolbarExtended view={view} />
            </div>

            <div className="pointer-events-auto hidden shrink-0 items-center gap-1 rounded-2xl border border-border bg-[rgba(5,7,10,0.68)] p-1 shadow-lg backdrop-blur-xl md:flex">
              <button
                type="button"
                onClick={recenterHome}
                className="flex h-8 w-8 items-center justify-center rounded-lg text-foreground-secondary hover:bg-surface-hover hover:text-foreground"
                title="Home / reset view"
              >
                <LocateFixed className="h-4 w-4" />
              </button>
              <button
                type="button"
                onClick={() => mapRef?.resetNorth?.()}
                className="flex h-8 w-8 items-center justify-center rounded-lg text-foreground-secondary hover:bg-surface-hover hover:text-foreground"
                title="Reset north"
              >
                <Compass className="h-4 w-4" />
              </button>
            </div>
          </div>

          <div className="pointer-events-auto hidden max-w-3xl items-center gap-2 overflow-x-auto rounded-2xl border border-[rgba(148,163,184,0.14)] bg-[rgba(5,7,10,0.62)] px-2 py-1.5 text-[10px] text-muted-foreground shadow-lg backdrop-blur-xl lg:flex">
            <div className="flex shrink-0 items-center gap-1.5 text-foreground-secondary">
              <SlidersHorizontal className="h-3.5 w-3.5 text-accent" />
              Map tuning
            </div>
            {[
              ["Satellite brightness", satelliteBrightness, setSatelliteBrightness, 60, 120, "%"],
              ["Overlay opacity", overlayOpacity, setOverlayOpacity, 20, 100, "%"],
              ["Terrain exaggeration", terrainExaggeration, setTerrainExaggeration, 1, 3, "x"],
            ].map(([label, value, setter, min, max, suffix]) => (
              <label key={label as string} className="flex shrink-0 items-center gap-1.5">
                <span>{label as string}</span>
                <input
                  type="range"
                  min={min as number}
                  max={max as number}
                  step={label === "Terrain exaggeration" ? 0.5 : 1}
                  value={value as number}
                  onChange={(e) => (setter as (value: number) => void)(Number(e.target.value))}
                  className="h-1 w-20 accent-primary"
                />
                <span className="w-8 font-data text-foreground-secondary">
                  {value as number}{suffix as string}
                </span>
              </label>
            ))}
          </div>
        </div>
      )}

      {!showToolbar && dockLeftContainer && createPortal(
        <WorkspaceSearch variant="dock" mapContext={activeMapContext} onClose={() => {}} onNavigate={(lng, lat) => setMapCenterOverride([lng, lat])} />,
        dockLeftContainer,
      )}

      {showSuggestionsPanel && false && (
        <div className="absolute top-16 right-3 z-20 w-[220px] max-h-[calc(100%-6rem)] overflow-y-auto pointer-events-auto panel-glass rounded-lg p-2 hidden lg:block">
          <SiteSuggestionsPanel
            compact
            projectId={project.id}
            projectType={project.project_type}
            centerLng={mapCenter[0]}
            centerLat={mapCenter[1]}
            roadFeatures={roadFeatures}
            buildingFeatures={buildingFeatures}
            onApplyBoundary={applyBoundary}
            onApplyAlignment={applyAlignment}
          />
        </div>
      )}

      {showElevationProfile && <ElevationProfileChart project={project} />}
      {view === "3d" && <Scene3DOverlay />}
      <DrawHud onConfirmSave={() => window.dispatchEvent(new CustomEvent("geoai:save-project"))} />

      <div className="workspace-coordinate-readout pointer-events-none absolute z-20 flex items-center gap-2 text-xs font-semibold text-white">
        {presentationView === "model" ? (
          <div className="workspace-coordinate-chip pointer-events-auto flex items-center gap-1.5 px-2">
            <span className="workspace-coordinate-dot size-1.5 rounded-full bg-white" aria-hidden="true" />
            <span className="text-[11px] font-medium">3D Model View</span>
            <button
              type="button"
              onClick={() => window.dispatchEvent(new CustomEvent("geoai:presentation", { detail: "site" }))}
              className="workspace-coordinate-action ml-1 rounded bg-white/15 px-1.5 py-0.5 text-[10px] font-semibold text-white transition-colors hover:bg-white/25"
            >
              Site View
            </button>
          </div>
        ) : (
          <button
            type="button"
            onClick={toggleCoordinateFormat}
            title="Click to switch between WGS84 (Lat/Lng) and UTM (meters)"
            className="workspace-coordinate-chip pointer-events-auto flex cursor-pointer items-center gap-1.5 px-2 transition-colors"
          >
            <LocateFixed className="workspace-coordinate-icon size-3.5 text-white" aria-hidden="true" />
            <span className="font-data tracking-tight">
              {(() => {
                const lat = mapCursor?.lngLat?.[1] ?? mapCenter[1];
                const lng = mapCursor?.lngLat?.[0] ?? mapCenter[0];
                if (coordinateFormat === "utm") {
                  const u = toUtm(lat, lng);
                  return `${u.zone}${u.hemisphere} ${Math.round(u.eastingM)} E · ${Math.round(u.northingM)} N`;
                }
                return `${Math.abs(lat).toFixed(5)}° ${lat < 0 ? "S" : "N"} · ${Math.abs(lng).toFixed(5)}° ${lng < 0 ? "W" : "E"}`;
              })()}
              {typeof mapCursor?.elevationM === "number" && Number.isFinite(mapCursor.elevationM) ? ` · Elev ${mapCursor.elevationM.toFixed(1)} m` : ""}
            </span>
          </button>
        )}
        {(() => {
          const scale = computeScaleBar(mapCursor?.metersPerPixel ?? 0);
          if (!scale) return null;
          return (
            <div aria-label={`Map scale ${scale.label}`} className="workspace-coordinate-chip workspace-scale-chip pointer-events-none flex items-center gap-1.5 px-2">
              <div
                style={{ width: scale.widthPx }}
                className="h-1.5 border-x-2 border-b-2 border-current"
              />
              <span className="font-data text-[10px] tracking-tight">{scale.label}</span>
            </div>
          );
        })()}
      </div>

      <div
        className="absolute inset-0"
        style={{
          filter: `brightness(${satelliteBrightness}%)`,
        }}
      >
        {(
          <CesiumView
            key={project.id}
            projectId={project.id}
            scenarioId={scenarioId ?? editableModel?.scenario_id ?? null}
            center={mapCenter}
            terrainExaggeration={terrainExaggeration}
            basemap={basemapFor3d(activeBasemap)}
            boundary={pendingGeometry?.kind === "boundary" ? pendingGeometry.geometry : drawnBoundary ?? project.boundary_geojson}
            alignment={pendingGeometry?.kind === "alignment" ? pendingGeometry.geometry : drawnAlignment ?? project.alignment_geojson}
            modelUrl={modelUrl ?? null}
            excavationUrl={excavationUrl ?? null}
            useModelLayers={false}
            roadFeatures={surveyModeEnabled && surveyLayers.surveyVectors ? engineeringLayerFeatures : roadFeatures}
            buildingFeatures={buildingFeatures}
            waterFeatures={waterFeatures}
            surveyMode={surveyModeEnabled}
            surveyGcpFeatures={surveyGcpFeatures}
            disableVendor3DTiles={surveyModeEnabled && !surveyLayers.visualBasemap}
            editor={editor}
            editableModel={editableModel}
            modelRevisionId={modelRevisionId}
            selectedComponentIds={selectedComponentIds}
            onSelectComponent={onSelectComponent}
            isDraftPreviewActive={isDraftPreviewActive}
            staged3dDiff={staged3dDiff}
          />
        )}
      </div>




    </div>
  );
}







