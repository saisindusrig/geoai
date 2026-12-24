import { create } from "zustand";

import type { AccuracyTier, EditableModelComponent, GeoJSONFeature, GeoJSONGeometry, GeometrySpec, JobStatus, Project } from "@/lib/types";
import type { RenderResolution } from "@/lib/bim-lod-4d";
import type { SiteSuggestion } from "@/lib/site-suggestions";
import { extractDesignMeshLayers } from "@/lib/design-mesh-layers";
import type { AnalysisClip, NamedSectionPlane, SectionClipLine } from "@/lib/editor-clipping";
import type { Scene3DObjectInfo, Scene3DLayerKey } from "@/lib/cesium-scene";
import { defaultScene3DLayers } from "@/lib/cesium-scene";
import { defaultCorridorWidth, geometryToVertices, type ToolHint } from "@/lib/map-draw";
import type { MeasurementMode, MeasurementReadout } from "@/lib/engineering-measurement";
import { STUDIO_REGISTRY, defaultStudioForProjectType } from "@/lib/studio-registry";
import type { MasterBuildStage } from "@/lib/site-assistant";
import {
  createStudioWorkflowSlice,
  INITIAL_STUDIO_WORKFLOW_STATE,
  type StudioWorkflowSlice,
} from "@/stores/slices/studioWorkflowSlice";
import {
  createStudioCollaborationSlice,
  INITIAL_STUDIO_COLLAB_STATE,
  type StudioCollaborationSlice,
} from "@/stores/slices/studioCollaborationSlice";
import {
  createDraftWorkspaceSlice,
  INITIAL_DRAFT_WORKSPACE_STATE,
  type DraftWorkspaceSlice,
} from "@/stores/slices/draftWorkspaceSlice";
import {
  createConflictAndStatusSlice,
  INITIAL_CONFLICT_AND_STATUS_STATE,
  INITIAL_UPDATING_BY_STUDIO,
  type ConflictAndStatusSlice,
} from "@/stores/slices/conflictAndStatusSlice";
import {
  createSelectionSlice,
  INITIAL_SELECTION_STATE,
  type SelectionSlice,
} from "@/stores/slices/selectionSlice";
import {
  createViewportLodSlice,
  INITIAL_VIEWPORT_LOD_STATE,
  type ViewportLodSlice,
} from "@/stores/slices/viewportLodSlice";
import {
  createProjectMemorySlice,
  INITIAL_PROJECT_MEMORY_STATE,
  type ProjectMemorySlice,
} from "@/stores/slices/projectMemorySlice";
import {
  createCanonicalParamsSlice,
  INITIAL_CANONICAL_PARAMS_STATE,
  type CanonicalParamsSlice,
} from "@/stores/slices/canonicalParamsSlice";
import {
  createStandardsUpdateSlice,
  INITIAL_STANDARDS_UPDATE_STATE,
  type StandardsUpdateSlice,
} from "@/stores/slices/standardsUpdateSlice";
import {
  createCompareAndRepairSlice,
  INITIAL_COMPARE_AND_REPAIR_STATE,
  type CompareAndRepairSlice,
} from "@/stores/slices/compareAndRepairSlice";

export type MapTool =
  | "select"
  | "draw-polygon"
  | "draw-line"
  | "draw-rectangle"
  | "draw-corridor"
  | "measure-distance"
  | "measure-area"
  | "suggest-site"
  | "edit-boundary"
  | "edit-alignment";

export type PendingSave = { kind: "boundary" | "alignment"; geometry: GeoJSONGeometry };
type SiteHistoryEntry = {
  order: number;
  drawnBoundary: GeoJSONGeometry | null;
  drawnAlignment: GeoJSONGeometry | null;
  pendingSave: PendingSave | null;
};
let workspaceEditOrder = 0;
export const nextWorkspaceEditOrder = () => ++workspaceEditOrder;

export type MeasureEntry = {
  id: string;
  kind: "distance" | "area";
  value: string;
  at: number;
};

export type Scene3DMeasureTool = "none" | MeasurementMode;

export type Scene3DLayerVisibility = Record<Scene3DLayerKey, boolean>;

export type MeasureUnit = "m" | "ft";

export type XrayMode = "off" | "concrete" | "envelope";

export interface ComponentUtilizationEntry {
  utilization: number;
  status: string;
  governingCombo?: string;
  N_kn?: number;
  V_kn?: number;
  M_knm?: number;
  codeClause?: string;
}

export interface ActiveClashFocus {
  issueId: number;
  componentAId: string;
  componentBId: string;
  centroid: [number, number, number];
  penetrationMm?: number;
  label?: string;
}
export type Context3dMode = "off" | "osm" | "google";
export type SatelliteLayerId = "none" | "sentinel2" | "worldcover" | "nasa_gibs" | "bhuvan";
export type PointCloudColorMode = "rgb" | "elevation";
export type SimMode = "none" | "4d" | "flythrough";

export interface FlythroughHudState {
  stationM: number;
  totalM: number;
  speedKmh: number;
  clearanceOk: boolean;
}

export interface FloodFreeboardStatus {
  freeboardM: number | null;
  waterElevationM: number;
  soffitElevationM: number | null;
}

export interface GradingMetrics {
  cutM3: number;
  fillM3: number;
  netBalanceM3: number;
  datumM: number;
}

export interface VectorLayerToggles {
  roads: boolean;
  railways: boolean;
  buildings: boolean;
  boundaries: boolean;
}

export interface HazardLayerToggles {
  waterway_catchment: boolean;
  steep_slope: boolean;
  corridor_clash: boolean;
  building_setback: boolean;
}

export interface RealityCaptureConfig {
  enabled: boolean;
  sourceType: "tileset" | "glb";
  tilesetUrl: string;
  localMeshUrl: string | null;
  localMeshName: string | null;
  ifcElements?: Array<{
    id: number;
    nodeName: string;
    ifcType: string;
    name: string;
    globalId: string;
    properties: Record<string, string | number | boolean>;
  }>;
  anchorLat: number | null;
  anchorLng: number | null;
  anchorAltM: number;
  headingDeg: number;
  scale: number;
  pointCloudMode: boolean;
  pointSize: number;
  colorMode: PointCloudColorMode;
}

const DEFAULT_REALITY_CAPTURE: RealityCaptureConfig = {
  enabled: false,
  sourceType: "tileset",
  tilesetUrl: "",
  localMeshUrl: null,
  localMeshName: null,
  anchorLat: null,
  anchorLng: null,
  anchorAltM: 0,
  headingDeg: 0,
  scale: 1,
  pointCloudMode: true,
  pointSize: 3,
  colorMode: "rgb",
};

export type LayerPreset = "planning" | "analysis" | "presentation";

export interface LayerVisibility {
  satellite: boolean;
  roads: boolean;
  buildings: boolean;
  terrain: boolean;
  tiles3d: boolean;
  projectModel: boolean;
  excavation: boolean;
  utilities: boolean;
}

export interface SurveyLayerVisibility {
  visualBasemap: boolean;
  surveyOrtho: boolean;
  surveyDem: boolean;
  surveyVectors: boolean;
  surveyGcp: boolean;
}

export interface ModelLayerVisibility {
  outer: boolean;
  inner: boolean;
  foundation: boolean;
  steel: boolean;
  concrete: boolean;
  drainage: boolean;
  electrical: boolean;
  pipeline: boolean;
  traffic: boolean;
}

export interface MapViewportState {
  center: [number, number];
  zoom: number;
  bearing: number;
  pitch: number;
}

export interface MapControls {
  zoomIn?: () => void;
  zoomOut?: () => void;
  flyHome?: () => void;
  resetNorth?: () => void;
  fitToProject?: () => void;
  exportPng?: () => boolean;
  getViewport?: () => MapViewportState;
  flyToViewport?: (v: MapViewportState) => void;
}

export interface MapCursorState {
  lngLat: [number, number] | null;
  elevationM?: number | null;
  metersPerPixel?: number | null;
  zoom: number;
  bearing: number;
  scaleLabel: string;
}

export const LAYER_PRESETS: Record<LayerPreset, Partial<LayerVisibility>> = {
  planning: { roads: true, buildings: true, terrain: true, projectModel: false, excavation: false },
  analysis: { roads: true, buildings: true, terrain: true, projectModel: true, excavation: true },
  presentation: { roads: false, buildings: true, terrain: true, projectModel: true, excavation: false },
};

const LAYER_TO_3D: Partial<Record<keyof LayerVisibility, Scene3DLayerKey>> = {
  terrain: "terrain",
  buildings: "buildings",
  roads: "roads",
  excavation: "excavation",
  projectModel: "flyover",
  utilities: "pipeline",
};

const SCENE3D_TO_LAYER: Partial<Record<Scene3DLayerKey, keyof LayerVisibility>> = {
  terrain: "terrain",
  buildings: "buildings",
  roads: "roads",
  excavation: "excavation",
  flyover: "projectModel",
  pipeline: "utilities",
};

function layerPatchToScene3d(partial: Partial<LayerVisibility>): Partial<Scene3DLayerVisibility> {
  const patch: Partial<Scene3DLayerVisibility> = {};
  for (const [key, value] of Object.entries(partial) as [keyof LayerVisibility, boolean][]) {
    const sceneKey = LAYER_TO_3D[key];
    if (sceneKey && value !== undefined) patch[sceneKey] = value;
  }
  return patch;
}

function scene3dPatchToLayers(partial: Partial<Scene3DLayerVisibility>): Partial<LayerVisibility> {
  const patch: Partial<LayerVisibility> = {};
  for (const [key, value] of Object.entries(partial) as [Scene3DLayerKey, boolean][]) {
    const layerKey = SCENE3D_TO_LAYER[key];
    if (layerKey && value !== undefined) patch[layerKey] = value;
  }
  return patch;
}

interface ProjectState
  extends StudioWorkflowSlice,
    StudioCollaborationSlice,
    DraftWorkspaceSlice,
    ConflictAndStatusSlice,
    SelectionSlice,
    ViewportLodSlice,
    ProjectMemorySlice,
    CanonicalParamsSlice,
    StandardsUpdateSlice,
    CompareAndRepairSlice {
  project: Project | null;
  setProject: (p: Project | null) => void;
  activeTool: MapTool;
  setActiveTool: (t: MapTool) => void;
  activateTool: (t: MapTool, hint?: ToolHint) => boolean;
  toolHint: ToolHint;
  setToolHint: (h: ToolHint) => void;
  drawnBoundary: GeoJSONGeometry | null;
  drawnAlignment: GeoJSONGeometry | null;
  setDrawnBoundary: (g: GeoJSONGeometry | null) => void;
  setDrawnAlignment: (g: GeoJSONGeometry | null) => void;
  drawVertices: [number, number][];
  drawingReadyFor: MapTool | null;
  setDrawVertices: (v: [number, number][]) => void;
  pushDrawVertex: (v: [number, number]) => void;
  popDrawVertex: () => void;
  clearDrawVertices: () => void;
  pendingSave: PendingSave | null;
  setPendingSave: (p: PendingSave | null) => void;
  finishDrawing: (p: PendingSave) => void;
  cancelDrawing: () => void;
  discardSiteDraft: () => void;
  siteEditOrder: number;
  siteHistoryUndo: SiteHistoryEntry[];
  siteHistoryRedo: SiteHistoryEntry[];
  undoSiteGeometry: () => void;
  redoSiteGeometry: () => void;
  drawingError: string | null;
  geometrySaving: boolean;
  editVertices: [number, number][];
  editSnapshot: [number, number][];
  setEditVertices: (v: [number, number][]) => void;
  initEditFromGeometry: (g: GeoJSONGeometry) => void;
  revertEditVertices: () => void;
  snapEnabled: boolean;
  toggleSnap: () => void;
  snapRadiusPx: number;
  setSnapRadiusPx: (n: number) => void;
  corridorWidthM: number;
  setCorridorWidthM: (n: number) => void;
  measureHistory: MeasureEntry[];
  pushMeasureHistory: (entry: Omit<MeasureEntry, "id" | "at">) => void;
  clearMeasureHistory: () => void;
  layers: LayerVisibility;
  toggleLayer: (key: keyof LayerVisibility) => void;
  setLayers: (partial: Partial<LayerVisibility>) => void;
  applyLayerPreset: (preset: LayerPreset) => void;
  measureUnit: MeasureUnit;
  toggleMeasureUnit: () => void;
  modelLayers: ModelLayerVisibility;
  toggleModelLayer: (key: keyof ModelLayerVisibility) => void;
  cesiumTool: "orbit" | "pan" | "zoom" | "section" | "exploded";
  setCesiumTool: (t: "orbit" | "pan" | "zoom" | "section" | "exploded") => void;
  activeJob: JobStatus | null;
  setActiveJob: (j: JobStatus | null) => void;
  siteSuggestions: SiteSuggestion[];
  setSiteSuggestions: (s: SiteSuggestion[]) => void;
  highlightedSuggestionId: string | null;
  setHighlightedSuggestionId: (id: string | null) => void;
  mapRef: MapControls | null;
  setMapControls: (c: MapControls | null) => void;
  mapReady: boolean;
  setMapReady: (ready: boolean) => void;
  mapCursor: MapCursorState | null;
  setMapCursor: (c: MapCursorState | null) => void;
  workspaceFullscreen: boolean;
  setWorkspaceFullscreen: (v: boolean) => void;
  scene3dLayers: Scene3DLayerVisibility;
  toggleScene3dLayer: (key: Scene3DLayerKey) => void;
  setScene3dLayers: (partial: Partial<Scene3DLayerVisibility>) => void;
  undergroundView: boolean;
  toggleUndergroundView: () => void;
  terrainAnalysisMode: "none" | "contours" | "slope" | "aspect";
  contourSpacingM: 1 | 5 | 10;
  setTerrainAnalysisMode: (mode: "none" | "contours" | "slope" | "aspect") => void;
  setContourSpacing: (spacing: 1 | 5 | 10) => void;
  coordinateFormat: "wgs84" | "utm";
  toggleCoordinateFormat: () => void;
  excavateSiteBoundary: boolean;
  toggleExcavateSiteBoundary: () => void;
  drawOrthoSnap: boolean;
  toggleDrawOrthoSnap: () => void;
  showElevationProfile: boolean;
  toggleElevationProfile: () => void;
  alignmentProfile: { distance_m: number; elevation_m: number | null; grade_pct: number | null }[];
  setAlignmentProfile: (points: { distance_m: number; elevation_m: number | null; grade_pct: number | null }[]) => void;
  earthworkSamples: { elevationsM: number[]; cellAreaM2: number } | null;
  setEarthworkSamples: (samples: { elevationsM: number[]; cellAreaM2: number } | null) => void;
  targetPadElevationM: number | null;
  setTargetPadElevationM: (m: number | null) => void;
  waterLevelEnabled: boolean;
  toggleWaterLevel: () => void;
  waterLevelM: number;
  setWaterLevelM: (m: number) => void;
  surveyBenchmarks: { id: string; lat: number; lng: number; elevationM: number | null }[];
  setSurveyBenchmarks: (points: { id: string; lat: number; lng: number; elevationM: number | null }[]) => void;
  selectedObject3d: Scene3DObjectInfo | null;
  setSelectedObject3d: (o: Scene3DObjectInfo | null) => void;
  scene3dMeasureTool: Scene3DMeasureTool;
  setScene3dMeasureTool: (t: Scene3DMeasureTool) => void;
  scene3dMeasureReadout: MeasurementReadout | null;
  setScene3dMeasureReadout: (s: MeasurementReadout | null) => void;
  surveyModeEnabled: boolean;
  setSurveyModeEnabled: (v: boolean) => void;
  surveyAccuracyTier: AccuracyTier;
  setSurveyAccuracyTier: (t: AccuracyTier) => void;
  surveyLayers: SurveyLayerVisibility;
  toggleSurveyLayer: (key: keyof SurveyLayerVisibility) => void;
  engineeringLayerFeatures: GeoJSONFeature[];
  setEngineeringLayerFeatures: (f: GeoJSONFeature[]) => void;
  surveyGcpFeatures: GeoJSONFeature[];
  setSurveyGcpFeatures: (f: GeoJSONFeature[]) => void;
  designMeshCatalog: { layer: string; name: string }[];
  designMeshVisibility: Record<string, boolean>;
  syncDesignMeshFromSpec: (spec: GeometrySpec | null | undefined) => void;
  toggleDesignMeshLayer: (layerId: string) => void;
  xrayMode: XrayMode;
  setXrayMode: (mode: XrayMode) => void;
  heatmapMode: boolean;
  setHeatmapMode: (enabled: boolean) => void;
  utilizationHeatmapEnabled: boolean;
  setUtilizationHeatmapEnabled: (enabled: boolean) => void;
  componentUtilizations: Record<string, ComponentUtilizationEntry>;
  setComponentUtilizations: (map: Record<string, ComponentUtilizationEntry>) => void;
  activeClashFocus: ActiveClashFocus | null;
  setActiveClashFocus: (focus: ActiveClashFocus | null) => void;
  federatedComponents: EditableModelComponent[];
  setFederatedComponents: (components: EditableModelComponent[]) => void;
  groundOpacity: number;
  setGroundOpacity: (opacity: number) => void;
  context3dMode: Context3dMode;
  setContext3dMode: (mode: Context3dMode) => void;
  satelliteLayer: SatelliteLayerId;
  setSatelliteLayer: (layer: SatelliteLayerId) => void;
  satelliteOpacity: number;
  setSatelliteOpacity: (opacity: number) => void;
  terrainReliefEnabled: boolean;
  setTerrainReliefEnabled: (enabled: boolean) => void;
  terrainReliefOpacity: number;
  setTerrainReliefOpacity: (opacity: number) => void;
  realityCapture: RealityCaptureConfig;
  setRealityCapture: (patch: Partial<RealityCaptureConfig>) => void;
  resetRealityCapture: () => void;
  surveyDemVisible: boolean;
  setSurveyDemVisible: (visible: boolean) => void;
  surveyDemVersion: number;
  bumpSurveyDemVersion: () => void;
  simMode: SimMode;
  setSimMode: (mode: SimMode) => void;
  constructionPhaseIndex: number;
  setConstructionPhaseIndex: (index: number) => void;
  isPlaying4D: boolean;
  setIsPlaying4D: (playing: boolean) => void;
  flythroughPlaying: boolean;
  setFlythroughPlaying: (playing: boolean) => void;
  flythroughSpeedKmh: 30 | 60 | 80;
  setFlythroughSpeedKmh: (speed: 30 | 60 | 80) => void;
  flythroughProgress: number;
  setFlythroughProgress: (progress: number) => void;
  flythroughHud: FlythroughHudState | null;
  setFlythroughHud: (hud: FlythroughHudState | null) => void;
  resetSimulation: () => void;
  floodEnabled: boolean;
  setFloodEnabled: (enabled: boolean) => void;
  floodOffsetM: number;
  setFloodOffsetM: (offset: number) => void;
  floodFreeboardStatus: FloodFreeboardStatus | null;
  setFloodFreeboardStatus: (status: FloodFreeboardStatus | null) => void;
  gradingPreviewEnabled: boolean;
  setGradingPreviewEnabled: (enabled: boolean) => void;
  targetDatumOffsetM: number;
  setTargetDatumOffsetM: (offset: number) => void;
  showCutFillHeatmap: boolean;
  setShowCutFillHeatmap: (show: boolean) => void;
  gradingMetrics: GradingMetrics | null;
  setGradingMetrics: (metrics: GradingMetrics | null) => void;
  vectorTilesEnabled: boolean;
  setVectorTilesEnabled: (enabled: boolean) => void;
  vectorLayers: VectorLayerToggles;
  setVectorLayer: (key: keyof VectorLayerToggles, visible: boolean) => void;
  spatialHazardsEnabled: boolean;
  setSpatialHazardsEnabled: (enabled: boolean) => void;
  waterwayBufferM: 30 | 50;
  setWaterwayBufferM: (bufferM: 30 | 50) => void;
  hazardLayers: HazardLayerToggles;
  setHazardLayer: (key: keyof HazardLayerToggles, visible: boolean) => void;
  spatialHazardSummary: Record<string, number> | null;
  setSpatialHazardSummary: (summary: Record<string, number> | null) => void;
  ssaoEnabled: boolean;
  setSsaoEnabled: (enabled: boolean) => void;
  instancedTreesEnabled: boolean;
  setInstancedTreesEnabled: (enabled: boolean) => void;
  viewportClip: AnalysisClip;
  setViewportClip: (clip: AnalysisClip) => void;
  sectionClipLine: SectionClipLine | null;
  setSectionClipLine: (line: SectionClipLine | null) => void;
  namedSectionPlanes: NamedSectionPlane[];
  activeSectionId: string | null;
  upsertNamedSectionPlane: (plane: NamedSectionPlane) => void;
  setActiveSectionId: (id: string | null) => void;
  toggleNamedSectionFlip: (id: string) => void;
  componentVisibilityOverrides: Record<string, boolean>;
  hiddenComponentIds: string[];
  setComponentVisibilityOverrides: (patch: Record<string, boolean>) => void;
  replaceComponentVisibilityOverrides: (overrides: Record<string, boolean>) => void;
  clearComponentVisibilityOverrides: () => void;
  resetViewportInspection: () => void;
  progressiveBuildStages: MasterBuildStage[] | null;
  progressiveBuildLabel: string | null;
  startProgressiveLayerBuild: (stages?: MasterBuildStage[] | null, label?: string | null) => void;
  clearProgressiveBuild: () => void;
  // Collaborative Staged Project Pipeline Slice (shared snapshot + strictly client-local view state)
  pipelineState: import("@/lib/project-events").ProjectPipelineState | null;
  pipelineLoaded: boolean;
  pipelineSseStatus: "connecting" | "connected" | "reconnecting" | "closed";
  pipelineHeadEtag: string | null;
  pipelineHeadRevisionId: number | null;
  pipelineEventSequence: number;
  pipelineActorRole: "viewer" | "reviewer" | "editor" | "owner";
  pipelineAllowedStudios: import("@/lib/project-events").PipelineStudioId[];
  activePipelineZoneId: string | null;
  activePipelineStageId: import("@/lib/project-events").PipelineStageId;
  pipelineGhostBoxes: import("@/lib/project-events").GhostPreviewBox[];
  setPipelineSnapshot: (snap: import("@/lib/project-events").PipelineSnapshotResponse | null) => void;
  setPipelineSseStatus: (status: "connecting" | "connected" | "reconnecting" | "closed") => void;
  setActivePipelineZoneId: (zoneId: string | null) => void;
  setActivePipelineStageId: (stageId: import("@/lib/project-events").PipelineStageId) => void;
  setPipelineGhostBoxes: (boxes: import("@/lib/project-events").GhostPreviewBox[]) => void;
  resetPipelineState: () => void;
}

export function isComponentDisplayVisible(
  component: Pick<EditableModelComponent, "id" | "visible">,
  overrides: Record<string, boolean>,
  hiddenIds?: readonly string[],
): boolean {
  if (Object.prototype.hasOwnProperty.call(overrides, component.id)) {
    return Boolean(overrides[component.id]);
  }
  if (hiddenIds && hiddenIds.includes(component.id)) {
    return false;
  }
  return component.visible !== false;
}

const DEFAULT_CLIP: AnalysisClip = { mode: "off", value: 0, size: 50 };

export const useProjectStore = create<ProjectState>((set, get) => ({
  project: null,
  setProject: (project) => set((state) => {
    if (state.project?.id === project?.id) return { project };
    const preservePinned = Boolean(state.studioPinnedFromUrl && project);
    const nextStudio = preservePinned
      ? state.activeStudio
      : defaultStudioForProjectType(project?.project_type);
    return {
      project, drawnBoundary: null, drawnAlignment: null, pendingSave: null, drawingError: null,
      activeTool: "select", toolHint: null, drawVertices: [], drawingReadyFor: null, editVertices: [], editSnapshot: [],
      geometrySaving: false, scene3dMeasureTool: "none", scene3dMeasureReadout: null, siteEditOrder: 0,
      selectedObject3d: null, activeJob: null, siteSuggestions: [], highlightedSuggestionId: null,
      measureHistory: [], engineeringLayerFeatures: [], surveyGcpFeatures: [],
      designMeshCatalog: [], designMeshVisibility: {},
      xrayMode: "off", heatmapMode: false, utilizationHeatmapEnabled: false, groundOpacity: 1.0, context3dMode: "off", satelliteLayer: "none", satelliteOpacity: 0.75, terrainReliefEnabled: false, terrainReliefOpacity: 1.0, realityCapture: DEFAULT_REALITY_CAPTURE, surveyDemVisible: true, simMode: "none", constructionPhaseIndex: 5, isPlaying4D: false, flythroughPlaying: false, flythroughSpeedKmh: 60, flythroughProgress: 0, flythroughHud: null, floodEnabled: false, floodOffsetM: 2.5, floodFreeboardStatus: null, gradingPreviewEnabled: false, targetDatumOffsetM: 0, showCutFillHeatmap: true, gradingMetrics: null, vectorTilesEnabled: false, vectorLayers: { roads: true, railways: true, buildings: true, boundaries: true }, spatialHazardsEnabled: false, waterwayBufferM: 30, hazardLayers: { waterway_catchment: true, steep_slope: true, corridor_clash: true, building_setback: true }, spatialHazardSummary: null, ssaoEnabled: true, instancedTreesEnabled: false, viewportClip: DEFAULT_CLIP,
      sectionClipLine: null,
      namedSectionPlanes: [],
      activeSectionId: null,
      componentVisibilityOverrides: {}, hiddenComponentIds: [],
      siteHistoryUndo: [], siteHistoryRedo: [], activeClashFocus: null, federatedComponents: [],
      ...INITIAL_STUDIO_WORKFLOW_STATE,
      ...INITIAL_STUDIO_COLLAB_STATE,
      ...INITIAL_DRAFT_WORKSPACE_STATE,
      ...INITIAL_CONFLICT_AND_STATUS_STATE,
      ...INITIAL_SELECTION_STATE,
      ...INITIAL_VIEWPORT_LOD_STATE,
      ...INITIAL_PROJECT_MEMORY_STATE,
      ...INITIAL_CANONICAL_PARAMS_STATE,
      ...INITIAL_STANDARDS_UPDATE_STATE,
      ...INITIAL_COMPARE_AND_REPAIR_STATE,
      paramsByStudio: {
        architecture: {},
        structural: {},
        mepf: {},
        civil: {},
      },
      updatingByStudio: { ...INITIAL_UPDATING_BY_STUDIO },
      activeStudio: nextStudio,
      viewportMode: preservePinned ? state.viewportMode : STUDIO_REGISTRY[nextStudio].defaultViewportEngine,
      active2dViewKind: preservePinned ? state.active2dViewKind : STUDIO_REGISTRY[nextStudio].default2DViewKind,
      studioPinnedFromUrl: false,
    };
  }),
  activeTool: "select",
  setActiveTool: (activeTool) =>
    set((s) => ({
      activeTool,
      drawVertices: activeTool === s.activeTool ? s.drawVertices : [],
      toolHint: activeTool === s.activeTool ? s.toolHint : null,
    })),
  activateTool: (activeTool, hint) => {
    const current = get();
    if (current.geometrySaving) return false;
    if (activeTool === current.activeTool && (activeTool.startsWith("draw-") || activeTool.startsWith("edit-"))) return true;
    const original = current.activeTool === "edit-alignment"
      ? current.drawnAlignment ?? current.project?.alignment_geojson
      : current.activeTool === "edit-boundary" ? current.drawnBoundary ?? current.project?.boundary_geojson : null;
    const editing = current.activeTool.startsWith("edit-");
    const hasUnfinishedSketch = current.drawVertices.length > 0 &&
      (current.activeTool.startsWith("draw-") || editing && JSON.stringify(current.drawVertices) !== JSON.stringify(original ? geometryToVertices(original) : []));
    if (hasUnfinishedSketch && !window.confirm("Discard the unfinished sketch and switch tools?")) return false;
    set((s) => {
      const projectType = s.project?.project_type ?? "flyover";
      const nextHint = hint ?? null;
      const corridorWidthM =
        activeTool === "draw-corridor"
          ? defaultCorridorWidth(projectType, nextHint)
          : s.corridorWidthM;
      return {
        activeTool,
        toolHint: nextHint,
        drawVertices: [],
        drawingError: null,
        selectedObject3d: null,
        scene3dMeasureTool: activeTool === "select" ? s.scene3dMeasureTool : "none",
        corridorWidthM,
      };
    });
    return true;
  },
  toolHint: null,
  setToolHint: (toolHint) => set({ toolHint }),
  drawnBoundary: null,
  drawnAlignment: null,
  setDrawnBoundary: (drawnBoundary) => set({ drawnBoundary }),
  setDrawnAlignment: (drawnAlignment) => set({ drawnAlignment }),
  drawVertices: [],
  drawingReadyFor: null,
  setDrawVertices: (drawVertices) => set({ drawVertices }),
  pushDrawVertex: (v) => set((s) => ({ drawVertices: [...s.drawVertices, v] })),
  popDrawVertex: () => set((s) => ({ drawVertices: s.drawVertices.slice(0, -1) })),
  clearDrawVertices: () => set({ drawVertices: [] }),
  pendingSave: null,
  drawingError: null,
  geometrySaving: false,
  cancelDrawing: () => set((s) => s.geometrySaving ? s : ({ activeTool: "select", drawVertices: [], drawingError: null, toolHint: null })),
  discardSiteDraft: () => set((s) => {
    if (s.geometrySaving || !s.pendingSave) return s;
    const order = nextWorkspaceEditOrder();
    const discardingBoundary = s.pendingSave.kind === "boundary";
    return {
      drawnBoundary: discardingBoundary ? null : s.drawnBoundary,
      drawnAlignment: discardingBoundary ? s.drawnAlignment : null,
      pendingSave: discardingBoundary
        ? s.drawnAlignment && { kind: "alignment", geometry: s.drawnAlignment }
        : s.drawnBoundary && { kind: "boundary", geometry: s.drawnBoundary },
      drawingError: null,
      siteEditOrder: order,
      siteHistoryUndo: [...s.siteHistoryUndo.slice(-19), { order, drawnBoundary: s.drawnBoundary, drawnAlignment: s.drawnAlignment, pendingSave: s.pendingSave }],
      siteHistoryRedo: [],
    };
  }),
  siteEditOrder: 0,
  siteHistoryUndo: [],
  siteHistoryRedo: [],
  undoSiteGeometry: () => set((s) => {
    const prev = s.siteHistoryUndo.at(-1);
    if (!prev || s.geometrySaving) return s;
    const current = { order: prev.order, drawnBoundary: s.drawnBoundary, drawnAlignment: s.drawnAlignment, pendingSave: s.pendingSave };
    return {
      siteHistoryUndo: s.siteHistoryUndo.slice(0, -1),
      siteHistoryRedo: [...s.siteHistoryRedo, current],
      drawnBoundary: prev.drawnBoundary,
      drawnAlignment: prev.drawnAlignment,
      pendingSave: prev.pendingSave,
    };
  }),
  redoSiteGeometry: () => set((s) => {
    const next = s.siteHistoryRedo.at(-1);
    if (!next || s.geometrySaving) return s;
    const current = { order: next.order, drawnBoundary: s.drawnBoundary, drawnAlignment: s.drawnAlignment, pendingSave: s.pendingSave };
    return {
      siteHistoryUndo: [...s.siteHistoryUndo, current],
      siteHistoryRedo: s.siteHistoryRedo.slice(0, -1),
      drawnBoundary: next.drawnBoundary,
      drawnAlignment: next.drawnAlignment,
      pendingSave: next.pendingSave,
    };
  }),
  setPendingSave: (pendingSave) => set({ pendingSave }),
  finishDrawing: (pendingSave) => set((s) => {
    if (s.geometrySaving) return s;
    const order = nextWorkspaceEditOrder();
    return {
      siteEditOrder: order,
      siteHistoryUndo: [...s.siteHistoryUndo.slice(-19), { order, drawnBoundary: s.drawnBoundary, drawnAlignment: s.drawnAlignment, pendingSave: s.pendingSave }],
      siteHistoryRedo: [],
      pendingSave, activeTool: "select", drawVertices: [], toolHint: null,
      ...(pendingSave.kind === "boundary" ? { drawnBoundary: pendingSave.geometry } : { drawnAlignment: pendingSave.geometry }),
    };
  }),
  editVertices: [],
  editSnapshot: [],
  setEditVertices: (editVertices) => set({ editVertices }),
  initEditFromGeometry: (g) => {
    const verts = geometryToVertices(g);
    set({ editVertices: verts, editSnapshot: [...verts] });
  },
  revertEditVertices: () => set((s) => ({ editVertices: [...s.editSnapshot] })),
  snapEnabled: true,
  toggleSnap: () => set((s) => ({ snapEnabled: !s.snapEnabled })),
  snapRadiusPx: 12,
  setSnapRadiusPx: (snapRadiusPx) => set({ snapRadiusPx }),
  corridorWidthM: 30,
  setCorridorWidthM: (corridorWidthM) => set({ corridorWidthM }),
  measureHistory: [],
  pushMeasureHistory: (entry) =>
    set((s) => ({
      measureHistory: [
        { ...entry, id: `${Date.now()}`, at: Date.now() },
        ...s.measureHistory,
      ].slice(0, 5),
    })),
  clearMeasureHistory: () => set({ measureHistory: [] }),
  layers: {
    satellite: false,
    roads: true,
    buildings: true,
    terrain: false,
    tiles3d: false,
    projectModel: true,
    excavation: true,
    utilities: true,
  },
  toggleLayer: (key) =>
    set((s) => {
      const next = !s.layers[key];
      const layers = { ...s.layers, [key]: next };
      const scene3dPatch = layerPatchToScene3d({ [key]: next });
      return {
        layers,
        scene3dLayers: { ...s.scene3dLayers, ...scene3dPatch },
      };
    }),
  setLayers: (partial) =>
    set((s) => ({
      layers: { ...s.layers, ...partial },
      scene3dLayers: { ...s.scene3dLayers, ...layerPatchToScene3d(partial) },
    })),
  applyLayerPreset: (preset) =>
    set((s) => {
      const partial = LAYER_PRESETS[preset];
      return {
        layers: { ...s.layers, ...partial },
        scene3dLayers: { ...s.scene3dLayers, ...layerPatchToScene3d(partial) },
      };
    }),
  measureUnit: "m",
  toggleMeasureUnit: () =>
    set((s) => ({ measureUnit: s.measureUnit === "m" ? "ft" : "m" })),
  modelLayers: {
    outer: true,
    inner: false,
    foundation: true,
    steel: false,
    concrete: true,
    drainage: true,
    electrical: false,
    pipeline: true,
    traffic: false,
  },
  toggleModelLayer: (key) =>
    set((s) => ({ modelLayers: { ...s.modelLayers, [key]: !s.modelLayers[key] } })),
  cesiumTool: "orbit",
  setCesiumTool: (cesiumTool) => set({ cesiumTool }),
  activeJob: null,
  setActiveJob: (activeJob) => set({ activeJob }),
  siteSuggestions: [],
  setSiteSuggestions: (siteSuggestions) => set({ siteSuggestions }),
  highlightedSuggestionId: null,
  setHighlightedSuggestionId: (highlightedSuggestionId) => set({ highlightedSuggestionId }),
  mapRef: null,
  setMapControls: (mapRef) => set({ mapRef }),
  mapReady: false,
  setMapReady: (mapReady) => set({ mapReady }),
  mapCursor: null,
  setMapCursor: (mapCursor) => set({ mapCursor }),
  workspaceFullscreen: false,
  setWorkspaceFullscreen: (workspaceFullscreen) => set({ workspaceFullscreen }),
  scene3dLayers: defaultScene3DLayers(),
  toggleScene3dLayer: (key) =>
    set((s) => {
      const next = !s.scene3dLayers[key];
      const scene3dLayers = { ...s.scene3dLayers, [key]: next };
      const layerPatch = scene3dPatchToLayers({ [key]: next });
      return {
        scene3dLayers,
        layers: { ...s.layers, ...layerPatch },
      };
    }),
  setScene3dLayers: (partial) =>
    set((s) => ({
      scene3dLayers: { ...s.scene3dLayers, ...partial },
      layers: { ...s.layers, ...scene3dPatchToLayers(partial) },
    })),
  undergroundView: false,
  toggleUndergroundView: () => set((s) => ({ undergroundView: !s.undergroundView })),
  terrainAnalysisMode: "none",
  contourSpacingM: 5,
  setTerrainAnalysisMode: (terrainAnalysisMode) => set({ terrainAnalysisMode }),
  setContourSpacing: (contourSpacingM) => set({ contourSpacingM }),
  coordinateFormat: "wgs84",
  toggleCoordinateFormat: () => set((s) => ({ coordinateFormat: s.coordinateFormat === "wgs84" ? "utm" : "wgs84" })),
  excavateSiteBoundary: false,
  toggleExcavateSiteBoundary: () => set((s) => ({ excavateSiteBoundary: !s.excavateSiteBoundary })),
  drawOrthoSnap: false,
  toggleDrawOrthoSnap: () => set((s) => ({ drawOrthoSnap: !s.drawOrthoSnap })),
  showElevationProfile: false,
  toggleElevationProfile: () => set((s) => ({ showElevationProfile: !s.showElevationProfile })),
  alignmentProfile: [],
  setAlignmentProfile: (alignmentProfile) => set({ alignmentProfile }),
  earthworkSamples: null,
  setEarthworkSamples: (earthworkSamples) => set({ earthworkSamples }),
  targetPadElevationM: null,
  setTargetPadElevationM: (targetPadElevationM) => set({ targetPadElevationM }),
  waterLevelEnabled: false,
  toggleWaterLevel: () => set((s) => ({ waterLevelEnabled: !s.waterLevelEnabled })),
  waterLevelM: 0,
  setWaterLevelM: (waterLevelM) => set({ waterLevelM }),
  surveyBenchmarks: [],
  setSurveyBenchmarks: (surveyBenchmarks) => set({ surveyBenchmarks }),
  selectedObject3d: null,
  setSelectedObject3d: (selectedObject3d) => set({ selectedObject3d }),
  scene3dMeasureTool: "none",
  setScene3dMeasureTool: (scene3dMeasureTool) => set({ scene3dMeasureTool }),
  scene3dMeasureReadout: null,
  setScene3dMeasureReadout: (scene3dMeasureReadout) => set({ scene3dMeasureReadout }),
  surveyModeEnabled: false,
  setSurveyModeEnabled: (surveyModeEnabled) => set({ surveyModeEnabled }),
  surveyAccuracyTier: "visual",
  setSurveyAccuracyTier: (surveyAccuracyTier) => set({ surveyAccuracyTier }),
  surveyLayers: {
    visualBasemap: true,
    surveyOrtho: true,
    surveyDem: true,
    surveyVectors: true,
    surveyGcp: true,
  },
  toggleSurveyLayer: (key) =>
    set((s) => ({ surveyLayers: { ...s.surveyLayers, [key]: !s.surveyLayers[key] } })),
  engineeringLayerFeatures: [],
  setEngineeringLayerFeatures: (engineeringLayerFeatures) => set({ engineeringLayerFeatures }),
  surveyGcpFeatures: [],
  setSurveyGcpFeatures: (surveyGcpFeatures) => set({ surveyGcpFeatures }),
  designMeshCatalog: [],
  designMeshVisibility: {},
  syncDesignMeshFromSpec: (spec) =>
    set((s) => {
      if (!spec?.objects?.length) {
        return { designMeshCatalog: [], designMeshVisibility: {} };
      }
      const groups = extractDesignMeshLayers(spec);
      const catalog = spec.objects.map((o) => ({
        layer: o.layer || "misc",
        name: o.name,
      }));
      const visibility: Record<string, boolean> = {};
      for (const group of groups) {
        visibility[group.id] = s.designMeshVisibility[group.id] ?? true;
      }
      return { designMeshCatalog: catalog, designMeshVisibility: visibility };
    }),
  toggleDesignMeshLayer: (layerId) =>
    set((s) => ({
      designMeshVisibility: {
        ...s.designMeshVisibility,
        [layerId]: !s.designMeshVisibility[layerId],
      },
    })),
  xrayMode: "off",
  setXrayMode: (xrayMode) => set({ xrayMode }),
  heatmapMode: false,
  setHeatmapMode: (heatmapMode) => set({ heatmapMode }),
  utilizationHeatmapEnabled: false,
  setUtilizationHeatmapEnabled: (utilizationHeatmapEnabled) => set({ utilizationHeatmapEnabled }),
  componentUtilizations: {},
  setComponentUtilizations: (componentUtilizations) => set({ componentUtilizations }),
  activeClashFocus: null,
  setActiveClashFocus: (activeClashFocus) => set({ activeClashFocus }),
  federatedComponents: [],
  setFederatedComponents: (federatedComponents) => set({ federatedComponents }),
  groundOpacity: 1.0,
  setGroundOpacity: (groundOpacity) =>
    set({ undergroundView: false, groundOpacity: Math.min(1, Math.max(0.1, Number.isFinite(groundOpacity) ? groundOpacity : 1)) }),
  context3dMode: "off",
  setContext3dMode: (context3dMode) => set({ context3dMode }),
  satelliteLayer: "none",
  setSatelliteLayer: (satelliteLayer) => set({ satelliteLayer }),
  satelliteOpacity: 0.75,
  setSatelliteOpacity: (satelliteOpacity) =>
    set({ satelliteOpacity: Math.min(1, Math.max(0, Number.isFinite(satelliteOpacity) ? satelliteOpacity : 0.75)) }),
  terrainReliefEnabled: false,
  setTerrainReliefEnabled: (terrainReliefEnabled) => set({ terrainReliefEnabled }),
  terrainReliefOpacity: 1.0,
  setTerrainReliefOpacity: (terrainReliefOpacity) =>
    set({ terrainReliefOpacity: Math.min(1, Math.max(0.1, Number.isFinite(terrainReliefOpacity) ? terrainReliefOpacity : 1.0)) }),
  realityCapture: DEFAULT_REALITY_CAPTURE,
  setRealityCapture: (patch) =>
    set((state) => ({
      realityCapture: {
        ...state.realityCapture,
        ...patch,
        pointSize: Math.min(
          8,
          Math.max(1, Number.isFinite(patch.pointSize ?? state.realityCapture.pointSize) ? (patch.pointSize ?? state.realityCapture.pointSize) : 3),
        ),
        scale: Math.max(
          0.01,
          Number.isFinite(patch.scale ?? state.realityCapture.scale) ? (patch.scale ?? state.realityCapture.scale) : 1,
        ),
      },
    })),
  resetRealityCapture: () => set({ realityCapture: DEFAULT_REALITY_CAPTURE }),
  surveyDemVisible: true,
  setSurveyDemVisible: (surveyDemVisible) => set({ surveyDemVisible }),
  surveyDemVersion: 0,
  bumpSurveyDemVersion: () => set((state) => ({ surveyDemVersion: state.surveyDemVersion + 1 })),
  simMode: "none",
  setSimMode: (simMode) =>
    set({
      simMode,
      isPlaying4D: false,
      flythroughPlaying: simMode === "flythrough",
      ...(simMode === "none" ? { flythroughProgress: 0, flythroughHud: null } : {}),
    }),
  constructionPhaseIndex: 5,
  setConstructionPhaseIndex: (index) =>
    set({ constructionPhaseIndex: Math.min(5, Math.max(0, Math.round(index))) }),
  isPlaying4D: false,
  setIsPlaying4D: (isPlaying4D) => set({ isPlaying4D }),
  progressiveBuildStages: null,
  progressiveBuildLabel: null,
  startProgressiveLayerBuild: (stages, label) =>
    set({
      simMode: "4d",
      constructionPhaseIndex: 0,
      isPlaying4D: true,
      ...(stages !== undefined ? { progressiveBuildStages: stages } : {}),
      ...(label !== undefined ? { progressiveBuildLabel: label } : {}),
    }),
  clearProgressiveBuild: () =>
    set({
      simMode: "none",
      constructionPhaseIndex: 5,
      isPlaying4D: false,
      progressiveBuildStages: null,
      progressiveBuildLabel: null,
    }),
  flythroughPlaying: false,
  setFlythroughPlaying: (flythroughPlaying) => set({ flythroughPlaying }),
  flythroughSpeedKmh: 60,
  setFlythroughSpeedKmh: (flythroughSpeedKmh) => set({ flythroughSpeedKmh }),
  flythroughProgress: 0,
  setFlythroughProgress: (flythroughProgress) =>
    set({ flythroughProgress: Math.min(1, Math.max(0, flythroughProgress)) }),
  flythroughHud: null,
  setFlythroughHud: (flythroughHud) => set({ flythroughHud }),
  resetSimulation: () =>
    set({
      simMode: "none",
      constructionPhaseIndex: 5,
      isPlaying4D: false,
      progressiveBuildStages: null,
      progressiveBuildLabel: null,
      flythroughPlaying: false,
      flythroughProgress: 0,
      flythroughHud: null,
    }),
  floodEnabled: false,
  setFloodEnabled: (floodEnabled) =>
    set({ floodEnabled, ...(floodEnabled ? {} : { floodFreeboardStatus: null }) }),
  floodOffsetM: 2.5,
  setFloodOffsetM: (floodOffsetM) =>
    set({
      floodOffsetM: Math.min(10, Math.max(-1, Number.isFinite(floodOffsetM) ? floodOffsetM : 2.5)),
    }),
  floodFreeboardStatus: null,
  setFloodFreeboardStatus: (floodFreeboardStatus) => set({ floodFreeboardStatus }),
  gradingPreviewEnabled: false,
  setGradingPreviewEnabled: (gradingPreviewEnabled) =>
    set({ gradingPreviewEnabled, ...(gradingPreviewEnabled ? {} : { gradingMetrics: null }) }),
  targetDatumOffsetM: 0,
  setTargetDatumOffsetM: (targetDatumOffsetM) =>
    set({
      targetDatumOffsetM: Math.min(
        6,
        Math.max(-6, Number.isFinite(targetDatumOffsetM) ? targetDatumOffsetM : 0),
      ),
    }),
  showCutFillHeatmap: true,
  setShowCutFillHeatmap: (showCutFillHeatmap) => set({ showCutFillHeatmap }),
  gradingMetrics: null,
  setGradingMetrics: (gradingMetrics) => set({ gradingMetrics }),
  vectorTilesEnabled: false,
  setVectorTilesEnabled: (vectorTilesEnabled) => set({ vectorTilesEnabled }),
  vectorLayers: { roads: true, railways: true, buildings: true, boundaries: true },
  setVectorLayer: (key, visible) =>
    set((state) => ({ vectorLayers: { ...state.vectorLayers, [key]: visible } })),
  spatialHazardsEnabled: false,
  setSpatialHazardsEnabled: (spatialHazardsEnabled) => set({ spatialHazardsEnabled }),
  waterwayBufferM: 30,
  setWaterwayBufferM: (waterwayBufferM) => set({ waterwayBufferM }),
  hazardLayers: {
    waterway_catchment: true,
    steep_slope: true,
    corridor_clash: true,
    building_setback: true,
  },
  setHazardLayer: (key, visible) =>
    set((state) => ({ hazardLayers: { ...state.hazardLayers, [key]: visible } })),
  spatialHazardSummary: null,
  setSpatialHazardSummary: (spatialHazardSummary) => set({ spatialHazardSummary }),
  ssaoEnabled: true,
  setSsaoEnabled: (ssaoEnabled) => set({ ssaoEnabled }),
  instancedTreesEnabled: false,
  setInstancedTreesEnabled: (instancedTreesEnabled) => set({ instancedTreesEnabled }),
  viewportClip: DEFAULT_CLIP,
  setViewportClip: (viewportClip) => set({ viewportClip }),
  sectionClipLine: null,
  setSectionClipLine: (sectionClipLine) => set({ sectionClipLine }),
  namedSectionPlanes: [],
  activeSectionId: null,
  upsertNamedSectionPlane: (plane) =>
    set((s) => {
      const idx = s.namedSectionPlanes.findIndex(
        (p) => p.id === plane.id || p.label === plane.label,
      );
      const next =
        idx >= 0
          ? s.namedSectionPlanes.map((p, i) => (i === idx ? plane : p))
          : [...s.namedSectionPlanes, plane];
      return {
        namedSectionPlanes: next,
        activeSectionId: plane.active ? plane.id : s.activeSectionId,
      };
    }),
  setActiveSectionId: (activeSectionId) => set({ activeSectionId }),
  toggleNamedSectionFlip: (id) =>
    set((s) => ({
      namedSectionPlanes: s.namedSectionPlanes.map((p) =>
        p.id === id ? { ...p, flipped: !p.flipped } : p,
      ),
    })),
  componentVisibilityOverrides: {},
  hiddenComponentIds: [],
  setComponentVisibilityOverrides: (patch) =>
    set((s) => {
      const next = { ...s.componentVisibilityOverrides, ...patch };
      return {
        componentVisibilityOverrides: next,
        hiddenComponentIds: Object.entries(next)
          .filter(([, visible]) => !visible)
          .map(([id]) => id),
      };
    }),
  replaceComponentVisibilityOverrides: (overrides) =>
    set({
      componentVisibilityOverrides: overrides,
      hiddenComponentIds: Object.entries(overrides)
        .filter(([, visible]) => !visible)
        .map(([id]) => id),
    }),
  clearComponentVisibilityOverrides: () =>
    set({ componentVisibilityOverrides: {}, hiddenComponentIds: [] }),
  resetViewportInspection: () => set({ xrayMode: "off", heatmapMode: false, utilizationHeatmapEnabled: false, activeClashFocus: null, undergroundView: false, groundOpacity: 1.0, viewportClip: DEFAULT_CLIP, sectionClipLine: null, namedSectionPlanes: [], activeSectionId: null, ...INITIAL_VIEWPORT_LOD_STATE, componentVisibilityOverrides: {}, hiddenComponentIds: [] }),
  // Unified 4-Studio Workflow & Collaboration Slices
  ...createStudioWorkflowSlice<ProjectState>(set),
  ...createStudioCollaborationSlice<ProjectState>(set),
  ...createDraftWorkspaceSlice<ProjectState>(set),
  ...createConflictAndStatusSlice<ProjectState>(set),
  ...createSelectionSlice<ProjectState>(set),
  ...createViewportLodSlice<ProjectState>(set),
  ...createProjectMemorySlice<ProjectState>(set),
  ...createCanonicalParamsSlice<ProjectState>(set),
  ...createStandardsUpdateSlice<ProjectState>(set),
  ...createCompareAndRepairSlice<ProjectState>(set),
  // Collaborative Staged Project Pipeline Slice
  pipelineState: null,
  pipelineLoaded: false,
  pipelineSseStatus: "closed",
  pipelineHeadEtag: null,
  pipelineHeadRevisionId: null,
  pipelineEventSequence: 0,
  pipelineActorRole: "viewer",
  pipelineAllowedStudios: [],
  activePipelineZoneId: null,
  activePipelineStageId: "concept",
  pipelineGhostBoxes: [],
  setPipelineSnapshot: (snap) =>
    set((s) => {
      if (!snap || !snap.pipeline) {
        return {
          pipelineState: null,
          pipelineLoaded: true,
          pipelineHeadEtag: snap?.etag ?? null,
          pipelineHeadRevisionId: snap?.head_revision_id ?? null,
          pipelineEventSequence: snap?.event_sequence ?? 0,
          pipelineActorRole: snap?.actor_role ?? "viewer",
          pipelineAllowedStudios: snap?.actor_allowed_studios ?? [],
          activePipelineZoneId: null,
          pipelineGhostBoxes: [],
        };
      }
      const zones = snap.pipeline.concept?.zones ?? [];
      const keepZone =
        s.activePipelineZoneId && zones.some((z) => z.zone_id === s.activePipelineZoneId)
          ? s.activePipelineZoneId
          : zones[0]?.zone_id ?? null;
      return {
        pipelineState: snap.pipeline,
        pipelineLoaded: true,
        pipelineHeadEtag: snap.etag,
        pipelineHeadRevisionId: snap.head_revision_id,
        pipelineEventSequence: snap.event_sequence,
        pipelineActorRole: snap.actor_role,
        pipelineAllowedStudios: snap.actor_allowed_studios,
        activePipelineZoneId: keepZone,
      };
    }),
  setPipelineSseStatus: (pipelineSseStatus) => set({ pipelineSseStatus }),
  setActivePipelineZoneId: (activePipelineZoneId) => set({ activePipelineZoneId }),
  setActivePipelineStageId: (activePipelineStageId) => set({ activePipelineStageId }),
  setPipelineGhostBoxes: (pipelineGhostBoxes) => set({ pipelineGhostBoxes }),
  resetPipelineState: () =>
    set({
      pipelineState: null,
      pipelineLoaded: false,
      pipelineSseStatus: "closed",
      pipelineHeadEtag: null,
      pipelineHeadRevisionId: null,
      pipelineEventSequence: 0,
      pipelineActorRole: "viewer",
      pipelineAllowedStudios: [],
      activePipelineZoneId: null,
      activePipelineStageId: "concept",
      pipelineGhostBoxes: [],
    }),
}));
