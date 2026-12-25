"use client";
import { createPortal } from "react-dom";
import { useWorkspacePanel } from "@/hooks/useWorkspacePanel";
import {outcome,type WorkspaceCommand} from "@/lib/workspace-assistant";
import { bindWorkspaceGraphics, resolveEffectiveQuality, terrainLodSettings, type GraphicsQuality, type GraphicsContextState } from "@/lib/workspace-graphics";
import { detectLocalHardware, type LocalHardwareProfile } from "@/lib/local-hardware";
import { readUserPreferences, USER_PREFS_UPDATED_EVENT, type UserPreferences } from "@/lib/user-preferences";
import { createTerrainReliefImageryProvider } from "@/lib/terrain-relief-provider";
import { sunAnglesFromEnu } from "@/lib/sun-study";
import { useProtectedFile } from "@/hooks/useProtectedFile";
import { useDeviceDarkMode } from "@/hooks/useDeviceDarkMode";
import { fillCanvasWhite, isCanvasBlankOrUniformlyDark } from "@/lib/site-assistant";
import {structuralFitRange,layoutEngineeringLabels,engineeringLabelText} from "@/lib/structural-display";
import {deformationPhase} from "@/lib/deformation-animation";
import type {FoundationOverlay} from "@/lib/foundation-visual";
import "cesium/Build/Cesium/Widgets/widgets.css";
import {frameEntities} from "@/lib/visual-framing";
import {modelFitRange} from "@/lib/model-framing";
import WorkspaceMouseControls from "./WorkspaceMouseControls";
import SupervisedPrimitiveControls from '../model-editor/SupervisedPrimitiveControls';
import { componentDisplayName } from "@/lib/component-presentation";
import MeasurementResult from "./MeasurementResult";
import { loadNativeGeometry } from "@/lib/native-catalog";
import { loadCadMeshes } from "@/lib/cad-mesh";
import { loadCesiumRuntime } from "@/lib/cesium-runtime";
import { cameraLease, cylinderFrame } from "@/lib/editor-transform";
import { generateBoundaryGrid, sampleLineStations } from "@/lib/geo/earthwork";
import type { EditableModelEditor } from "@/hooks/useEditableModelEditor";

import {
  applyGlobeTranslucency,
  cesiumDevLog,
  corridorRing,
  sampleTerrainHeightM,
  createFlatTerrain,
  buildDesignModelMatrix,
  resetGlobeTranslucency,
  resetImageryAlpha,
  estimateBuildingHeight,
  objectInfoFromFeature,
  roadWidthM,
  type Scene3DLayerKey,
} from "@/lib/cesium-scene";
import {
  applyPhotorealisticTilesQuality,
  createPhotorealisticTileState,
  destroyPhotorealisticTiles,
  setPhotorealisticTilesVisible,
  syncPhotorealisticTiles,
  type PhotorealisticTileState,
} from "@/lib/cesium-photorealistic-tiles";
import { lineLengthM } from "@/lib/geo";
import { corridorFromLine, geometryToVertices, rectangleFromCorners, sampleAlignmentPen, verticesToLine, verticesToPolygon, wrapLongitude } from "@/lib/map-draw";
import { alignmentError, boundaryError } from "@/lib/boundary-validation";
import {
  fetchMapRuntimeConfig,
  loadCesiumBasemapProvider,
  type MapBasemap,
} from "@/lib/map-imagery";
import { MAP_COLORS } from "@/lib/map-colors";
import { designModelAnchor, alignmentBearing, modelLayerVisibility } from "@/lib/project-workflow";
import { applyDesignMeshVisibilityWhenReady } from "@/lib/design-mesh-layers";
import type { EditableModelComponent, EditableModelDocument, GeoJSONFeature, GeoJSONGeometry } from "@/lib/types";
import type { Staged3DDiffSummary } from "@/stores/slices/draftWorkspaceSlice";
import { isComponentDisplayVisible, useProjectStore } from "@/stores/projectStore";
import { buildSelectionHierarchyPath } from "@/stores/slices/selectionSlice";
import { CESIUM_SSE_BY_RESOLUTION, LOD_TIER_LABEL_BY_RESOLUTION } from "@/stores/slices/viewportLodSlice";
import { isComponentVisibleInUnifiedLayers } from "@/lib/editable-model";
import { useCallback, useEffect, useEffectEvent, useMemo, useRef, useState } from "react";
import { Maximize2, Minimize2, X } from "lucide-react";
import SectionXrayPopover from "@/components/map/SectionXrayPopover";
import { buildSandboxMapPrimitives, extractCesiumPickPayload, pickSandboxRay, type CesiumPickPayload, type SandboxPickIndex } from "@/lib/sandbox-cesium";
import { measurementAreaError, type MeasurementPoint } from "@/lib/engineering-measurement";
import { computeCesiumSectionPlanes, namedSectionToCesiumPlane, obliqueNormalEnu, type AnalysisClip } from "@/lib/editor-clipping";
export { computeCesiumSectionPlanes, namedSectionToCesiumPlane };
import { installCesiumTransform } from "@/lib/cesium-transform";
import EngineeringEvidencePanel from "@/components/map/EngineeringEvidencePanel";
import SunStudyControls from "@/components/map/SunStudyControls";
import { resolveAutomaticTerrain } from "@/lib/automatic-terrain";
import { modelDisplayElevation, globalBuildingsVisible } from "@/lib/model-display-elevation";
import * as turf from "@turf/turf";
import { api, fetchSpatialHazards, getSurveyDem, type SpatialHazardProperties, type SurveyDemData } from "@/lib/api";
import { createVectorTileImageryProvider } from "@/lib/vector-tile-provider";
import { useWorkspaceMap } from "@/components/layout/WorkspaceMapContext";

interface CesiumViewProps {
  localSandbox?: boolean;
  projectId?: number;
  scenarioId?: number | null;
  center: [number, number];
  boundary?: GeoJSONGeometry | null;
  alignment?: GeoJSONGeometry | null;
  modelUrl?: string | null;
  excavationUrl?: string | null;
  useModelLayers?: boolean;
  roadFeatures?: GeoJSONFeature[];
  buildingFeatures?: GeoJSONFeature[];
  waterFeatures?: GeoJSONFeature[];
  surveyGcpFeatures?: GeoJSONFeature[];
  surveyMode?: boolean;
  disableVendor3DTiles?: boolean;
  basemap?: MapBasemap;
  modelOpacity?: number;
  terrainExaggeration?: number;
  editor?: EditableModelEditor;
  editableModel?: EditableModelDocument | null;
  modelRevisionId?: number;
  selectedComponentIds?: string[];
  onSelectComponent?: (id: string | null, additive?: boolean) => void;
  fitRequest?: number;
  isDraftPreviewActive?: boolean;
  staged3dDiff?: Staged3DDiffSummary | null;
}

const LAYER_DS: Scene3DLayerKey[] = [
  "roads",
  "buildings",
  "water",
  "trees",
  "pipeline",
  "construction",
  "labels",
];

type CesiumInputHandler = {
  isDestroyed?: () => boolean;
  destroy: () => void;
};

function destroyInputHandler(handler: CesiumInputHandler | null | undefined) {
  if (!handler) return;
  try {
    if (handler.isDestroyed?.()) return;
    handler.destroy();
  } catch {
    /* handler or viewer already torn down */
  }
}

export interface SplitUniformState {
  plane: { x: number; y: number; z: number; w: number };
  active: number;
}

export function computeCesiumSplitPlanes(
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  Cesium: any,
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  scene: any,
  splitRatio: number,
  anchorLng: number,
  anchorLat: number,
  anchorElevM: number,
) {
  const ratio = Number.isFinite(splitRatio) ? Math.min(1, Math.max(0, splitRatio)) : 0.5;
  const anchorOrigin = Cesium.Cartesian3.fromDegrees(anchorLng, anchorLat, anchorElevM);
  const enuMatrix = Cesium.Transforms.eastNorthUpToFixedFrame(anchorOrigin);
  const enuInv = Cesium.Matrix4.inverse(enuMatrix, new Cesium.Matrix4());
  const enuUp = Cesium.Cartesian3.normalize(
    Cesium.Matrix4.multiplyByPointAsVector(enuMatrix, Cesium.Cartesian3.UNIT_Z, new Cesium.Cartesian3()),
    new Cesium.Cartesian3(),
  );
  const enuHorizPlane = Cesium.Plane.fromPointNormal(anchorOrigin, enuUp);

  const canvasW = Math.max(1, scene?.canvas?.clientWidth || 800);
  const canvasH = Math.max(1, scene?.canvas?.clientHeight || 600);
  const splitX = ratio * canvasW;
  const midY = 0.5 * canvasH;

  let splitWorldPt = anchorOrigin;
  try {
    const ray = scene.camera.getPickRay(new Cesium.Cartesian2(splitX, midY));
    if (ray) {
      const hit = Cesium.IntersectionTests.rayPlane(ray, enuHorizPlane);
      if (hit) splitWorldPt = hit;
    }
  } catch {
    splitWorldPt = anchorOrigin;
  }

  const rawRight = scene.camera.rightWC ?? scene.camera.right ?? Cesium.Cartesian3.UNIT_X;
  const camRight = Cesium.Cartesian3.normalize(Cesium.Cartesian3.clone(rawRight), new Cesium.Cartesian3());
  const leftNormalWorld = Cesium.Cartesian3.negate(camRight, new Cesium.Cartesian3());
  const rightNormalWorld = camRight;

  const ptEnu = Cesium.Matrix4.multiplyByPoint(enuInv, splitWorldPt, new Cesium.Cartesian3());
  const leftNormEnu = Cesium.Cartesian3.normalize(
    Cesium.Matrix4.multiplyByPointAsVector(enuInv, leftNormalWorld, new Cesium.Cartesian3()),
    new Cesium.Cartesian3(),
  );
  const rightNormEnu = Cesium.Cartesian3.normalize(
    Cesium.Matrix4.multiplyByPointAsVector(enuInv, rightNormalWorld, new Cesium.Cartesian3()),
    new Cesium.Cartesian3(),
  );

  const leftPlaneEnu = Cesium.Plane.fromPointNormal(ptEnu, leftNormEnu);
  const rightPlaneEnu = Cesium.Plane.fromPointNormal(ptEnu, rightNormEnu);

  const viewMat = scene.camera.viewMatrix;
  const viewRot = Cesium.Matrix4.getMatrix3(viewMat, new Cesium.Matrix3());
  const ptEC = Cesium.Matrix4.multiplyByPoint(viewMat, splitWorldPt, new Cesium.Cartesian3());
  const leftNormEC = Cesium.Cartesian3.normalize(
    Cesium.Matrix3.multiplyByVector(viewRot, leftNormalWorld, new Cesium.Cartesian3()),
    new Cesium.Cartesian3(),
  );
  const rightNormEC = Cesium.Cartesian3.normalize(
    Cesium.Matrix3.multiplyByVector(viewRot, rightNormalWorld, new Cesium.Cartesian3()),
    new Cesium.Cartesian3(),
  );

  return {
    ratio,
    enuMatrix,
    leftClippingPlane: Cesium.ClippingPlane.fromPlane(leftPlaneEnu),
    rightClippingPlane: Cesium.ClippingPlane.fromPlane(rightPlaneEnu),
    leftPlaneEC: {
      x: leftNormEC.x,
      y: leftNormEC.y,
      z: leftNormEC.z,
      w: -Cesium.Cartesian3.dot(leftNormEC, ptEC),
    },
    rightPlaneEC: {
      x: rightNormEC.x,
      y: rightNormEC.y,
      z: rightNormEC.z,
      w: -Cesium.Cartesian3.dot(rightNormEC, ptEC),
    },
  };
}

export function bindSplitClippingToCollection(
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  Cesium: any,
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  collection: any,
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  clippingPlanes: any,
  uniformState: SplitUniformState,
): void {
  if (!collection) return;
  collection.clippingPlanes = clippingPlanes;
  const count = typeof collection.length === "number" ? collection.length : 0;
  for (let i = 0; i < count; i += 1) {
    const prim = collection.get(i);
    if (!prim) continue;
    if ("clippingPlanes" in prim) {
      prim.clippingPlanes = clippingPlanes;
    }
    const app = prim.appearance;
    if (app && typeof app.fragmentShaderSource === "string") {
      if (!app.fragmentShaderSource.includes("u_splitPlaneEC")) {
        const injected =
          `uniform vec4 u_splitPlaneEC;\nuniform float u_splitClipActive;\n` +
          app.fragmentShaderSource.replace(
            "void main() {",
            "void main() {\n  if (u_splitClipActive > 0.5 && dot(v_positionEC, u_splitPlaneEC.xyz) + u_splitPlaneEC.w < 0.0) { discard; }",
          );
        if (typeof app._fragmentShaderSource === "string") {
          app._fragmentShaderSource = injected;
        } else {
          const desc = Object.getOwnPropertyDescriptor(app, "fragmentShaderSource");
          if (desc?.writable) {
            app.fragmentShaderSource = injected;
          }
        }
      }
      if (!app.uniforms) {
        app.uniforms = {};
      }
      if (!app.uniforms.u_splitPlaneEC) {
        app.uniforms.u_splitPlaneEC = new Cesium.Cartesian4(
          uniformState.plane.x,
          uniformState.plane.y,
          uniformState.plane.z,
          uniformState.plane.w,
        );
      }
      if (app.uniforms.u_splitClipActive === undefined) {
        app.uniforms.u_splitClipActive = uniformState.active;
      }
      prim._struvoSplitUniformState = uniformState;
    }
  }
}

export function syncCollectionSplitUniforms(
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  collection: any,
  uniformState: SplitUniformState,
): void {
  if (!collection) return;
  const count = typeof collection.length === "number" ? collection.length : 0;
  for (let i = 0; i < count; i += 1) {
    const prim = collection.get(i);
    const app = prim?.appearance;
    if (!app?.uniforms) continue;
    if (app.uniforms.u_splitPlaneEC) {
      app.uniforms.u_splitPlaneEC.x = uniformState.plane.x;
      app.uniforms.u_splitPlaneEC.y = uniformState.plane.y;
      app.uniforms.u_splitPlaneEC.z = uniformState.plane.z;
      app.uniforms.u_splitPlaneEC.w = uniformState.plane.w;
    }
    app.uniforms.u_splitClipActive = uniformState.active;
  }
}

export default function CesiumView({
  localSandbox = false,
  projectId,
  scenarioId,
  center,
  boundary,
  alignment,
  modelUrl: modelSourceUrl,
  excavationUrl: excavationSourceUrl,
  useModelLayers = false,
  roadFeatures = [],
  buildingFeatures = [],
  waterFeatures = [],
  surveyGcpFeatures = [],
  surveyMode = false,
  disableVendor3DTiles = false,
  basemap = "satellite",
  modelOpacity = 1,
  terrainExaggeration = 1,
  editor,
  editableModel,
  modelRevisionId,
  selectedComponentIds = [],
  onSelectComponent,
  fitRequest = 0,
  isDraftPreviewActive: propDraftPreviewActive,
  staged3dDiff: propStaged3dDiff,
}: CesiumViewProps) {
  const storeDraftPreviewActive = useProjectStore((s) => s.isDraftPreviewActive);
  const storeStaged3dDiff = useProjectStore((s) => s.staged3dDiff);
  const compareActive = useProjectStore((s) => s.compareActive);
  const compareMode = useProjectStore((s) => s.compareMode);
  const compareSplitRatio = useProjectStore((s) => s.compareSplitRatio);
  const isDraftPreviewActive = propDraftPreviewActive ?? storeDraftPreviewActive;
  const staged3dDiff = propStaged3dDiff !== undefined ? propStaged3dDiff : storeStaged3dDiff;
  const modelUrl = useProtectedFile(editableModel || editor ? null : modelSourceUrl);
  const excavationUrl = useProtectedFile(excavationSourceUrl);
  const { creditsContainer, dockRightContainer } = useWorkspaceMap();
  const deviceDarkMode = useDeviceDarkMode();
  const [snipState, setSnipState] = useState<{ start: { x: number; y: number } | null; current: { x: number; y: number } | null; onCapture: (url: string) => void } | null>(null);
  useEffect(() => {
    const onSnip = (event: Event) => {
      const cb = (event as CustomEvent<{ onCapture?: (url: string) => void }>).detail?.onCapture;
      if (!cb) return;
      setSnipState({ start: null, current: null, onCapture: cb });
    };
    window.addEventListener("geoai:snip-viewport", onSnip);
    return () => window.removeEventListener("geoai:snip-viewport", onSnip);
  }, []);
  useEffect(() => {
    if (!snipState) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.preventDefault();
      setSnipState(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [snipState]);
  const drawingTool = useProjectStore(state => state.activeTool);
  const geometryForEditing = useRef({ boundary, alignment });
  geometryForEditing.current = { boundary, alignment };
  const onSelectComponentRef = useRef(onSelectComponent);
  useEffect(() => { onSelectComponentRef.current = onSelectComponent; }, [onSelectComponent]);
  const containerRef = useRef<HTMLDivElement>(null);
  const [runtimeRetry, setRuntimeRetry] = useState(0);
  const isFullscreen = useProjectStore((state) => state.workspaceFullscreen);
  const toggleFullscreen = useCallback(() => {
    window.dispatchEvent(new Event("geoai:toggle-focus"));
  }, []);
  const graphicsEditor = Boolean(editor);
  const [graphicsQuality, setGraphicsQuality] = useState<GraphicsQuality>(() => readUserPreferences().graphicsQuality);
  const [showMapLabels, setShowMapLabels] = useState<boolean>(() => readUserPreferences().showMapLabels);
  const [autoSnapTerrain, setAutoSnapTerrain] = useState<boolean>(() => readUserPreferences().autoSnapTerrain);
  const [showGridHelper, setShowGridHelper] = useState<boolean>(() => readUserPreferences().showGridHelper);
  const [hardwareProfile, setHardwareProfile] = useState<LocalHardwareProfile | null>(null);
  const hardwareRef = useRef<LocalHardwareProfile | null>(null);
  hardwareRef.current = hardwareProfile;
  useEffect(() => {
    let active = true;
    void detectLocalHardware().then((profile) => {
      if (active) setHardwareProfile(profile);
    });
    const applyPrefs = (next: UserPreferences) => {
      if (next.graphicsQuality) setGraphicsQuality(next.graphicsQuality);
      setShowMapLabels(next.showMapLabels);
      setAutoSnapTerrain(next.autoSnapTerrain);
      setShowGridHelper(next.showGridHelper);
    };
    const onPrefsUpdated = (event: Event) => {
      const next = (event as CustomEvent<UserPreferences>).detail;
      if (next) applyPrefs(next);
    };
    const onStorage = (event: StorageEvent) => {
      if (event.key === "struvocivil:user-prefs:v1") applyPrefs(readUserPreferences());
    };
    window.addEventListener(USER_PREFS_UPDATED_EVENT, onPrefsUpdated);
    window.addEventListener("storage", onStorage);
    return () => {
      active = false;
      window.removeEventListener(USER_PREFS_UPDATED_EVENT, onPrefsUpdated);
      window.removeEventListener("storage", onStorage);
    };
  }, []);
  const {
    open: graphicsMenuOpen, dismiss: dismissGraphics, toggle: toggleGraphics,
    panelProps: graphicsPanelProps, triggerProps: graphicsTriggerProps,
  } = useWorkspacePanel("graphics", true);
  const qualityRef = useRef<GraphicsQuality>(graphicsQuality);
  qualityRef.current = graphicsQuality;
  const [graphicsContext, setGraphicsContext] = useState<GraphicsContextState>("ready");
  const graphicsRef = useRef<ReturnType<typeof bindWorkspaceGraphics> | null>(null);
  useEffect(() => { graphicsRef.current?.update(); }, [graphicsQuality, hardwareProfile]);
  // Presentation only: inspect the unchanged model independently of site terrain.
  const [modelView, setModelView] = useState(false);
  useEffect(() => {
    window.dispatchEvent(new CustomEvent("geoai:presentation-view", { detail: modelView ? "model" : "site" }));
  }, [modelView]);
  const [hoveredName, setHoveredName] = useState<string | null>(null);
  const modelViewRef = useRef(modelView);
  modelViewRef.current = modelView;
  const connectionInspectionRef=useRef(false);
  const dimensionsVisible = false;
  const dimensionsVisibleRef=useRef(false);
  const [componentPreview,setComponentPreview]=useState<EditableModelComponent|null>(null);
  useEffect(()=>{
    const preview=(event:Event)=>setComponentPreview((event as CustomEvent<EditableModelComponent|null>).detail);
    window.addEventListener("geoai:component-preview",preview);
    return()=>window.removeEventListener("geoai:component-preview",preview);
  },[]);
  useEffect(()=>{
    dimensionsVisibleRef.current=dimensionsVisible;
    for(const entity of dataSourcesRef.current.get("editable-model")?.entities.values??[])if(entity.id.startsWith("platform-dimension:"))entity.show=dimensionsVisible&&!connectionInspectionRef.current;
    viewerRef.current?.scene.requestRender();
  },[dimensionsVisible]);
  const effectiveScenarioId = scenarioId ?? editableModel?.scenario_id ?? null;
  const [elasticState,setElasticResults]=useState<{sourceScope?:string;assistantCommand?:WorkspaceCommand;paths:number[][][];label:string;mode:string;overlayThroughSolids?:boolean;fit?:boolean;componentIds?:string[];colors?:string[];focus?:number[];fitRange?:number;fitPitch?:number;fitHeadingOffset?:number;focusComponentIds?:string[];fitPoints?:number[][];nodeMarkers?:{name:string;position:number[];componentId?:string;inspectionKey?:string}[];polygons?:{positions:number[][];basePositions?:number[][];color:string;componentId:string;alpha?:number;inspectionKey?:string}[];arrowIndices?:number[];bars?:FoundationOverlay['bars'];visualMode?:string;hideModel?:boolean;displayOpacity?:Record<string,number>;pathStyles?:string[];selectedComponentId?:string;inspectionKeys?:string[];floorSystem?:boolean;animation?:{basePaths:number[][][];periodSeconds:number}}|null>(null);
  const overlayScope=`${editableModel?.project_id ?? projectId ?? "none"}:${effectiveScenarioId ?? "none"}:${modelRevisionId ?? "none"}`;
  const elasticResults=editor?.platformPreview?.proposal || editor?.platformPreview?.specialist ? null : elasticState?.sourceScope===overlayScope ? elasticState : null;
  const structuralOpacityKey=JSON.stringify(elasticResults?.displayOpacity??{});
  const solverDiagram = !!elasticResults && ["deformation", "axial", "shear", "moment", "reactions", "loads"].includes(elasticResults.mode);
  const analysisFocusKey=(elasticResults?.focusComponentIds ?? (solverDiagram ? elasticResults?.componentIds : undefined))?.join('\n')??'';
  useEffect(()=>{const update=(event:Event)=>{const detail=(event as CustomEvent).detail as (NonNullable<typeof elasticResults>&{clearMode?:string})|null;setElasticResults(current=>{if(detail?.clearMode)return current?.mode===detail.clearMode ? null:current;if(detail===null&&['finite-bearing-schematic','footing-flexure-demand','rc-flexure-layout','foundation-integrated','structural-visual'].includes(current?.mode??''))return current;return detail ? {...detail,sourceScope:overlayScope}:null;});};window.addEventListener('geoai:elastic-results',update);return()=>window.removeEventListener('geoai:elastic-results',update);},[overlayScope]);
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const viewerRef = useRef<any>(null);
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const cesiumRef = useRef<any>(null);
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const dataSourcesRef = useRef<Map<string, any>>(new Map());
  const pickMetadataRef = useRef<Map<string, CesiumPickPayload>>(new Map());
  const sandboxPickIndexRef = useRef<SandboxPickIndex | null>(null);
  const selectedComponentIdsRef = useRef<string[]>(selectedComponentIds);
  selectedComponentIdsRef.current = selectedComponentIds;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const sandboxCollectionRef = useRef<any>(null);
  const sandboxRenderedDocRef = useRef<EditableModelDocument | null>(null);
  const [sandboxBuildEpoch, setSandboxBuildEpoch] = useState(0);
  const photorealisticTilesRef = useRef<PhotorealisticTileState>(createPhotorealisticTileState());
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const context3dTilesetRef = useRef<any>(null);
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const satelliteOverlayLayerRef = useRef<any>(null);
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const terrainReliefLayerRef = useRef<any>(null);
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const realityCapturePrimitiveRef = useRef<{ kind: "tileset" | "glb"; key: string; primitive: any } | null>(null);
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const surveyDemLayerRef = useRef<any>(null);
  const [surveyDemData, setSurveyDemData] = useState<SurveyDemData | null>(null);
  const [inspectedIfcElement, setInspectedIfcElement] = useState<{
    ifcType: string;
    name: string;
    globalId: string;
    properties: Record<string, string | number | boolean>;
  } | null>(null);
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const floodWaterPrimitiveRef = useRef<any>(null);
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const gradingMeshPrimitiveRef = useRef<any>(null);
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const beforeStructCollectionRef = useRef<any>(null);
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const afterStructCollectionRef = useRef<any>(null);
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const beforeClippingPlanesRef = useRef<any>(null);
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const afterClippingPlanesRef = useRef<any>(null);
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const sectionClippingPlanesRef = useRef<any>(null);
  const beforeClipUniformRef = useRef<SplitUniformState>({
    plane: { x: 0, y: 0, z: 0, w: 0 },
    active: 0,
  });
  const afterClipUniformRef = useRef<SplitUniformState>({
    plane: { x: 0, y: 0, z: 0, w: 0 },
    active: 0,
  });
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const vectorTileLayerRef = useRef<{ layer: any; provider: ReturnType<typeof createVectorTileImageryProvider> } | null>(null);
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const hazardsDataSourceRef = useRef<any>(null);
  const [inspectedHazard, setInspectedHazard] = useState<SpatialHazardProperties | null>(null);
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const savedFlythroughCameraRef = useRef<{ position: any; direction: any; up: any } | null>(null);
  const flythroughPathRef = useRef<{
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    positionProp: any;
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    orientationProp: any;
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    startTime: any;
    totalMeters: number;
    durationSec: number;
  } | null>(null);
  const [acceptedPlacement, setAcceptedPlacement] = useState<{ longitude: number; latitude: number; elevation: number | null; offset: number; heading: number; status: string;vertical_reference?:{type?:string;datumName?:string};terrain_version_id?:number|null } | null>(null);
  const [terrainStatus, setTerrainStatus] = useState("WORLD TERRAIN · CHECKING");
  const [terrainDetail, setTerrainDetail] = useState("Selecting terrain automatically…");
  const [terrainRetry, setTerrainRetry] = useState(0);
  const [buildingStatus, setBuildingStatus] = useState<string | null>(null);
  const [projectTerrain, setProjectTerrain] = useState<{ id: number; state: string; ion_asset_id: number; coverage: GeoJSONGeometry } | null>(null);
  const measurementSamples = useRef<MeasurementPoint[]>([]);
  const measurementRequest = useRef(0);
  const measurementQueue = useRef<Promise<void>>(Promise.resolve());
  const measurementFinished = useRef(false);
  const handlerRef = useRef<CesiumInputHandler | null>(null);
  const sitePickRef = useRef<((event:{position:{x:number;y:number}})=>void) | null>(null);
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const modelsRef = useRef<{ main: any; excav: any }>({ main: null, excav: null });
  const basemapRef = useRef(basemap);
  const mapRuntimeRef = useRef<{ cesium_ion_token: string | null; google_maps_api_key: string | null }>({
    cesium_ion_token: null,
    google_maps_api_key: null,
  });

  const [error, setError] = useState("");
  const foundationMarkersRef=useRef<{position:import('cesium').Cartesian3;key:string;name:string;box?:{x:number;y:number;width:number;height:number}}[]>([]);
  const [foundationAppearance,setFoundationAppearance]=useState<Record<string,number>>({});
  useEffect(()=>{const update=(event:Event)=>{setFoundationAppearance((event as CustomEvent<Record<string,number>>).detail??{});};window.addEventListener('geoai:foundation-appearance',update);return()=>window.removeEventListener('geoai:foundation-appearance',update);},[]);
  const [analysisClip, setAnalysisClip] = useState<AnalysisClip>({ mode: "off", value: 0, size: 50 });
  const [previewClip, setPreviewClip] = useState<AnalysisClip | null>(null);
  const xrayMode = useProjectStore((s) => s.xrayMode);
  const heatmapMode = useProjectStore((s) => s.heatmapMode);
  const utilizationHeatmapEnabled = useProjectStore((s) => s.utilizationHeatmapEnabled);
  const componentUtilizations = useProjectStore((s) => s.componentUtilizations);
  const activeClashFocus = useProjectStore((s) => s.activeClashFocus);
  const federatedComponents = useProjectStore((s) => s.federatedComponents);
  const groundOpacity = useProjectStore((s) => s.groundOpacity);
  const context3dMode = useProjectStore((s) => s.context3dMode);
  const satelliteLayer = useProjectStore((s) => s.satelliteLayer);
  const satelliteOpacity = useProjectStore((s) => s.satelliteOpacity);
  const realityCapture = useProjectStore((s) => s.realityCapture);
  const surveyDemVisible = useProjectStore((s) => s.surveyDemVisible);
  const surveyDemVersion = useProjectStore((s) => s.surveyDemVersion);
  const simMode = useProjectStore((s) => s.simMode);
  const constructionPhaseIndex = useProjectStore((s) => s.constructionPhaseIndex);
  const isPlaying4D = useProjectStore((s) => s.isPlaying4D);
  const flythroughPlaying = useProjectStore((s) => s.flythroughPlaying);
  const flythroughSpeedKmh = useProjectStore((s) => s.flythroughSpeedKmh);
  const flythroughProgress = useProjectStore((s) => s.flythroughProgress);
  const setConstructionPhaseIndex = useProjectStore((s) => s.setConstructionPhaseIndex);
  const setIsPlaying4D = useProjectStore((s) => s.setIsPlaying4D);
  const progressiveBuildStages = useProjectStore((s) => s.progressiveBuildStages);
  const progressiveBuildLabel = useProjectStore((s) => s.progressiveBuildLabel);
  const startProgressiveLayerBuild = useProjectStore((s) => s.startProgressiveLayerBuild);
  const clearProgressiveBuild = useProjectStore((s) => s.clearProgressiveBuild);
  const setFlythroughPlaying = useProjectStore((s) => s.setFlythroughPlaying);
  const setFlythroughProgress = useProjectStore((s) => s.setFlythroughProgress);
  const setFlythroughHud = useProjectStore((s) => s.setFlythroughHud);
  const floodEnabled = useProjectStore((s) => s.floodEnabled);
  const floodOffsetM = useProjectStore((s) => s.floodOffsetM);
  const setFloodFreeboardStatus = useProjectStore((s) => s.setFloodFreeboardStatus);
  const gradingPreviewEnabled = useProjectStore((s) => s.gradingPreviewEnabled);
  const targetDatumOffsetM = useProjectStore((s) => s.targetDatumOffsetM);
  const showCutFillHeatmap = useProjectStore((s) => s.showCutFillHeatmap);
  const setGradingMetrics = useProjectStore((s) => s.setGradingMetrics);
  const vectorTilesEnabled = useProjectStore((s) => s.vectorTilesEnabled);
  const vectorLayers = useProjectStore((s) => s.vectorLayers);
  const spatialHazardsEnabled = useProjectStore((s) => s.spatialHazardsEnabled);
  const waterwayBufferM = useProjectStore((s) => s.waterwayBufferM);
  const hazardLayers = useProjectStore((s) => s.hazardLayers);
  const setSpatialHazardSummary = useProjectStore((s) => s.setSpatialHazardSummary);
  const ssaoEnabled = useProjectStore((s) => s.ssaoEnabled);
  const setSsaoEnabled = useProjectStore((s) => s.setSsaoEnabled);
  const terrainReliefEnabled = useProjectStore((s) => s.terrainReliefEnabled);
  const terrainReliefOpacity = useProjectStore((s) => s.terrainReliefOpacity);
  const viewportClip = useProjectStore((s) => s.viewportClip);
  const sectionClipLine = useProjectStore((s) => s.sectionClipLine);
  const namedSectionPlanes = useProjectStore((s) => s.namedSectionPlanes);
  const effectiveClip = viewportClip.mode !== "off" ? viewportClip : analysisClip;
  const effectiveClipRef = useRef(effectiveClip);
  effectiveClipRef.current = effectiveClip;
  const editableBounds = useMemo(() => {
    const comps = editableModel?.components ?? [];
    if (!comps.length) {
      return {
        x: [-40, 40] as [number, number],
        y: [-30, 30] as [number, number],
        z: [-15, 35] as [number, number],
        center: [0, 0, 0] as [number, number, number],
      };
    }
    let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity, minZ = Infinity, maxZ = -Infinity;
    for (const c of comps) {
      const [px, py, pz] = c.transform.position;
      if (c.geometry.kind === "cylinder" || c.geometry.kind === "sweep") {
        const sx = c.geometry.start[0], sy = c.geometry.start[1], sz = c.geometry.start[2];
        const ex = c.geometry.end[0], ey = c.geometry.end[1], ez = c.geometry.end[2];
        minX = Math.min(minX, sx, ex); maxX = Math.max(maxX, sx, ex);
        minY = Math.min(minY, sy, ey); maxY = Math.max(maxY, sy, ey);
        minZ = Math.min(minZ, sz, ez); maxZ = Math.max(maxZ, sz, ez);
      } else if (c.geometry.kind === "box" || c.geometry.kind === "extrusion") {
        const [sx, sy, sz] = c.geometry.size ?? [1, 1, 1];
        minX = Math.min(minX, px - (sx * c.transform.scale[0]) / 2);
        maxX = Math.max(maxX, px + (sx * c.transform.scale[0]) / 2);
        minY = Math.min(minY, py - (sy * c.transform.scale[1]) / 2);
        maxY = Math.max(maxY, py + (sy * c.transform.scale[1]) / 2);
        minZ = Math.min(minZ, pz - (sz * c.transform.scale[2]) / 2);
        maxZ = Math.max(maxZ, pz + (sz * c.transform.scale[2]) / 2);
      } else {
        const nativeMesh = c.metadata?._native_mesh as
          | { vertices_m?: number[][]; bounds_m?: [[number, number, number], [number, number, number]] }
          | undefined;
        const inlineVerts =
          (c.geometry as { vertices?: number[][] }).vertices ?? nativeMesh?.vertices_m;
        if (Array.isArray(inlineVerts) && inlineVerts.length > 0) {
          for (const v of inlineVerts) {
            const vx = px + (v[0] ?? 0) * c.transform.scale[0];
            const vy = py + (v[1] ?? 0) * c.transform.scale[1];
            const vz = pz + (v[2] ?? 0) * c.transform.scale[2];
            minX = Math.min(minX, vx); maxX = Math.max(maxX, vx);
            minY = Math.min(minY, vy); maxY = Math.max(maxY, vy);
            minZ = Math.min(minZ, vz); maxZ = Math.max(maxZ, vz);
          }
        } else if (nativeMesh?.bounds_m && nativeMesh.bounds_m.length === 2) {
          const [bMin, bMax] = nativeMesh.bounds_m;
          minX = Math.min(minX, px + bMin[0] * c.transform.scale[0]);
          maxX = Math.max(maxX, px + bMax[0] * c.transform.scale[0]);
          minY = Math.min(minY, py + bMin[1] * c.transform.scale[1]);
          maxY = Math.max(maxY, py + bMax[1] * c.transform.scale[1]);
          minZ = Math.min(minZ, pz + bMin[2] * c.transform.scale[2]);
          maxZ = Math.max(maxZ, pz + bMax[2] * c.transform.scale[2]);
        } else {
          const w = (c.universal?.geometry?.width_mm ?? 1000) / 1000;
          const l = (c.universal?.geometry?.length_mm ?? c.universal?.geometry?.width_mm ?? 1000) / 1000;
          const h = (c.universal?.geometry?.height_mm ?? 1000) / 1000;
          minX = Math.min(minX, px - (w * c.transform.scale[0]) / 2);
          maxX = Math.max(maxX, px + (w * c.transform.scale[0]) / 2);
          minY = Math.min(minY, py - (l * c.transform.scale[1]) / 2);
          maxY = Math.max(maxY, py + (l * c.transform.scale[1]) / 2);
          minZ = Math.min(minZ, pz - (h * c.transform.scale[2]) / 2);
          maxZ = Math.max(maxZ, pz + (h * c.transform.scale[2]) / 2);
        }
      }
    }
    if (!Number.isFinite(minX)) {
      return {
        x: [-40, 40] as [number, number],
        y: [-30, 30] as [number, number],
        z: [-15, 35] as [number, number],
        center: [0, 0, 0] as [number, number, number],
      };
    }
    return {
      x: [Math.floor(minX - 1), Math.ceil(maxX + 1)] as [number, number],
      y: [Math.floor(minY - 1), Math.ceil(maxY + 1)] as [number, number],
      z: [Math.floor(minZ - 1), Math.ceil(maxZ + 1)] as [number, number],
      center: [0.5 * (minX + maxX), 0.5 * (minY + maxY), 0.5 * (minZ + maxZ)] as [number, number, number],
    };
  }, [editableModel?.components]);
  const [transformPointer, setTransformPointer] = useState<{x:number;y:number}|null>(null);
  const [transformReadout, setTransformReadout] = useState<string | null>(null);
  const [cameraOutside,setCameraOutside]=useState(false);
  const [cadMeshError, setCadMeshError] = useState<string | null>(null);
  const [loaded, setLoaded] = useState(false);
  useEffect(()=>{
    const viewer=viewerRef.current,C=cesiumRef.current;if(!loaded||!viewer||!C)return;
    let pressed=false;
    const capture=(event:Event)=>{
      const e=event as MouseEvent;if(e.button!==0||useProjectStore.getState().scene3dMeasureTool!=='none')return;
      const box=viewer.canvas.getBoundingClientRect(),x=e.clientX-box.left,y=e.clientY-box.top;
      const marker=foundationMarkersRef.current.find(m=>{const p=C.SceneTransforms.worldToWindowCoordinates(viewer.scene,m.position);if(m.box)return x>=m.box.x&&x<=m.box.x+m.box.width&&y>=m.box.y&&y<=m.box.y+m.box.height;if(!p)return false;const lines=m.name.split('\n');return Math.abs(x-p.x-12)<=Math.max(...lines.map(l=>l.length))*3.4+8&&Math.abs(y-p.y-14)<=lines.length*6.5+5;});
      const surfaceKey=!marker&&viewer.canvas.getAttribute('data-floor-system')==='true'?viewer.scene.drillPick(new C.Cartesian2(x,y),20).map((hit:{id?:import('cesium').Entity})=>hit.id?.properties?.getValue?.(viewer.clock.currentTime)).filter((p:{engineeringPickPriority?:number}|undefined)=>p&&!!p.engineeringPickPriority).sort((a:{engineeringPickPriority:number},b:{engineeringPickPriority:number})=>b.engineeringPickPriority-a.engineeringPickPriority).map((p:{foundationCheckKey?:string})=>p.foundationCheckKey).find(Boolean):undefined;
      const key=marker?.key??surfaceKey;
      if(!key&&!pressed)return;
      e.preventDefault();e.stopImmediatePropagation();
      if(key&&(e.type==='pointerdown'||e.type==='click'&&!pressed)){pressed=true;viewer.canvas.setAttribute('data-foundation-last-inspected',key);window.dispatchEvent(new CustomEvent('geoai:foundation-inspect',{detail:{key}}));}
      if(e.type==='click')pressed=false;
    };
    const events=['pointerdown','mousedown','pointerup','mouseup','click'];for(const type of events)viewer.canvas.addEventListener(type,capture,true);
    return()=>{for(const type of events)viewer.canvas.removeEventListener(type,capture,true);};
  },[loaded]);
  /** Bumped after terrain provider switches so clamped entities re-bind to the globe. */
  const [terrainEpoch, setTerrainEpoch] = useState(0);
  const layers = useProjectStore((s) => s.layers);
  const surveyLayers = useProjectStore((s) => s.surveyLayers);
  const modelLayers = useProjectStore((s) => s.modelLayers);
  const cesiumTool = useProjectStore((s) => s.cesiumTool);
  const scene3dLayers = useProjectStore((s) => s.scene3dLayers);
  const undergroundView = useProjectStore((s) => s.undergroundView);
  const terrainAnalysisMode = useProjectStore((s) => s.terrainAnalysisMode);
  const contourSpacingM = useProjectStore((s) => s.contourSpacingM);
  const excavateSiteBoundary = useProjectStore((s) => s.excavateSiteBoundary);
  const showElevationProfile = useProjectStore((s) => s.showElevationProfile);
  const waterLevelEnabled = useProjectStore((s) => s.waterLevelEnabled);
  const waterLevelM = useProjectStore((s) => s.waterLevelM);
  const surveyBenchmarks = useProjectStore((s) => s.surveyBenchmarks);
  const scene3dMeasureTool = useProjectStore((s) => s.scene3dMeasureTool);
  const boundaryDraft = useProjectStore((s) => s.drawnBoundary);
  const alignmentDraft = useProjectStore((s) => s.drawnAlignment);
  const measurementReadout = useProjectStore((s) => s.scene3dMeasureReadout);
  const measureUnit = useProjectStore((s) => s.measureUnit);
  useEffect(() => {
    const viewer = viewerRef.current;
    if (!loaded || !viewer || viewer.isDestroyed()) return;
    const canvas = viewer.canvas;
    canvas.dataset.viewportTool = scene3dMeasureTool !== "none" ? "measure"
      : drawingTool.startsWith("draw-") ? "draw" : drawingTool.startsWith("edit-") ? "site-edit" : editor?.tool ?? "select";
    setHoveredName(null);
    return () => { delete canvas.dataset.viewportTool; };
  }, [loaded, drawingTool, editor?.tool, scene3dMeasureTool]);
  const resetMeasurement = useCallback(() => {
    const viewer = viewerRef.current;
    if (viewer && !viewer.isDestroyed()) {
      for (const entity of [...viewer.entities.values]) {
        if (entity.id.startsWith("measurement-")) viewer.entities.remove(entity);
      }
      viewer.scene.requestRender();
    }
    measurementSamples.current = [];
    measurementFinished.current = false;
    measurementRequest.current++;
    measurementQueue.current = Promise.resolve();
    useProjectStore.getState().setScene3dMeasureReadout(null);
  }, []);
  const designMeshCatalog = useProjectStore((s) => s.designMeshCatalog);
  const designMeshVisibility = useProjectStore((s) => s.designMeshVisibility);
  const componentVisibilityOverrides = useProjectStore((s) => s.componentVisibilityOverrides);
  const hiddenComponentIds = useProjectStore((s) => s.hiddenComponentIds);
  const renderResolution = useProjectStore((s) => s.renderResolution);

  const centerLng = center[0];
  const centerLat = center[1];
  const sandboxBounds = useRef<import("cesium").BoundingSphere | null>(null);
  const sandboxWasFitted = useRef(false);
  const initialSiteFit = useRef<{ viewer: import("cesium").Viewer; scope: string } | null>(null);
  const analysisOverlayActive = useRef(false);
  const foundationInspectionRef = useRef(false);
  const sandboxCameraReady = useRef(false);
  const sandboxFlightGeneration = useRef(0);
  const initialEarthFlown = useRef(false);
  const sandboxFitRequest = useRef(fitRequest);
  const sandboxLastOrigin = useRef<string | null>(null);
  const [sandboxHasImagery, setSandboxHasImagery] = useState(false);
  const [imageryError, setImageryError] = useState<string | null>(null);
  const placementProjectId = editableModel?.project_id ?? projectId;
  const hasModelOrigin = Boolean(editableModel && (editableModel.origin.lng !== 0 || editableModel.origin.lat !== 0));
  const previewLng = hasModelOrigin ? editableModel!.origin.lng : centerLng;
  const previewLat = hasModelOrigin ? editableModel!.origin.lat : centerLat;
  const [contextGround, setContextGround] = useState<{ lng: number; lat: number; epoch: number; height: number | null } | null>(null);
  const terrainReady = layers.terrain && (terrainStatus.includes("VISUAL REFERENCE") || terrainStatus.startsWith("PROJECT TERRAIN"));
  const previewHeight = !localSandbox && terrainReady && contextGround?.lng === previewLng && contextGround?.lat === previewLat && contextGround?.epoch === terrainEpoch ? contextGround.height : null;
  useEffect(()=>{window.dispatchEvent(new CustomEvent("geoai:terrain-changed",{detail:{version:projectTerrain?.id ?? null}}));},[terrainEpoch,projectTerrain?.id]);
  const displayElevation = modelDisplayElevation(editableModel?.origin.elevation_m ?? 0, acceptedPlacement, previewHeight);
  useEffect(()=>{
    const locate=(event:Event)=>{
      const viewer=viewerRef.current,C=cesiumRef.current;
      if(!viewer || !C || viewer.isDestroyed())return;
      const id=(event as CustomEvent<string>).detail;
      const entity=dataSourcesRef.current.get("editable-model")?.entities.getById(`editable:${id}`);
      const position=entity?.position?.getValue(C.JulianDate.now());
      if(position) {
        const radius=Number(entity?.properties?.getValue(C.JulianDate.now())?.previewRadiusM) || 15;
        viewer.camera.flyToBoundingSphere(new C.BoundingSphere(position,radius),{duration:0.7,offset:new C.HeadingPitchRange(viewer.camera.heading,C.Math.toRadians(-58),modelFitRange(radius, Number((viewer.camera.frustum as {fovy?:number}).fovy ?? Math.PI/3), viewer.canvas.clientWidth/Math.max(1,viewer.canvas.clientHeight)))});
      }
    };
    const frameAssembly=()=>{
      const viewer=viewerRef.current,C=cesiumRef.current;
      if(!viewer || !C || viewer.isDestroyed())return;
      const now=C.JulianDate.now();
      const entities: import("cesium").Entity[]=dataSourcesRef.current.get("editable-model")?.entities.values ?? [];
      const spheres=entities.filter(e=>e.id.startsWith("editable:industrial-platform-5x3:") || e.id.startsWith("editable:platform-addon:")).flatMap(e=>{
        const point=e.position?.getValue(now);return point?[new C.BoundingSphere(point,Number(e.properties?.getValue(now)?.previewRadiusM)||1)]:[];
      });
      if(spheres.length){const bounds=C.BoundingSphere.fromBoundingSpheres(spheres);viewer.camera.cancelFlight();viewer.camera.lookAt(bounds.center,new C.HeadingPitchRange(C.Math.toRadians(-25),C.Math.toRadians(-25),modelFitRange(bounds.radius, Number((viewer.camera.frustum as {fovy?:number}).fovy ?? Math.PI/3), viewer.canvas.clientWidth/Math.max(1,viewer.canvas.clientHeight))));viewer.camera.lookAtTransform(C.Matrix4.IDENTITY);}
    };
    window.addEventListener("geoai:locate-component",locate);
    window.addEventListener("geoai:frame-platform-assembly",frameAssembly);
    return()=>{window.removeEventListener("geoai:locate-component",locate);window.removeEventListener("geoai:frame-platform-assembly",frameAssembly);};
  },[]);
  useEffect(() => {
    const update = (event: Event) => setAnalysisClip((event as CustomEvent<AnalysisClip>).detail);
    window.addEventListener("geoai:analysis-clip",update);
    return () => window.removeEventListener("geoai:analysis-clip",update);
  }, []);
  useEffect(() => {
    const viewer=viewerRef.current, C=cesiumRef.current;
    if(!viewer || !C || !loaded) return;
    const highlight=(event:Event)=>{
      const point=(event as CustomEvent<{longitude?:number;latitude?:number;elevation?:number;local?:[number,number,number]}>).detail;
      const ds=getDs(viewer,C,"analysis-location"); ds.entities.removeAll();
      if(!point) {viewer.scene.requestRender();return;}
      let position;
      if(point.local && editableModel){
        const frame=C.Transforms.eastNorthUpToFixedFrame(C.Cartesian3.fromDegrees(acceptedPlacement?.longitude ?? editableModel.origin.lng,acceptedPlacement?.latitude ?? editableModel.origin.lat,displayElevation));
        const heading=(acceptedPlacement?.heading ?? editableModel.origin.heading_deg)*Math.PI/180;
        const [x,y,z]=point.local;
        position=C.Matrix4.multiplyByPoint(frame,new C.Cartesian3(x*Math.cos(heading)-y*Math.sin(heading),x*Math.sin(heading)+y*Math.cos(heading),z),new C.Cartesian3());
      }else if(point.longitude != null && point.latitude != null && point.elevation != null) position=C.Cartesian3.fromDegrees(point.longitude,point.latitude,point.elevation);
      if(position)ds.entities.add({position,point:{pixelSize:10,color:C.Color.fromCssColorString("#60a5fa"),disableDepthTestDistance:Infinity}});
      viewer.scene.requestRender();
    };
    window.addEventListener("geoai:analysis-location",highlight);
    return ()=>window.removeEventListener("geoai:analysis-location",highlight);
  },[loaded,editableModel,acceptedPlacement,displayElevation]);
  useEffect(()=>{
    const viewer=viewerRef.current,C=cesiumRef.current;
    if(!loaded||!viewer||!C||!editableModel)return;
    let connectionOverlay: import('cesium').Primitive | null=null;
    let barOverlay: import('cesium').Primitive | null=null;
    let removeLabelProjection:(()=>void)|undefined;
    let removeAnimationRender:(()=>void)|undefined;
    const draw=(event:Event)=>{
      if(connectionOverlay){viewer.scene.primitives.remove(connectionOverlay);connectionOverlay=null;}
      const data=(event as CustomEvent<{assistantCommand?:WorkspaceCommand;paths:number[][][];label:string;mode:string;overlayThroughSolids?:boolean;fit?:boolean;componentIds?:string[];colors?:string[];focus?:number[];fitRange?:number;fitPitch?:number;fitHeadingOffset?:number;focusComponentIds?:string[];fitPoints?:number[][];nodeMarkers?:{name:string;position:number[];componentId?:string;inspectionKey?:string}[];polygons?:{positions:number[][];basePositions?:number[][];color:string;componentId:string;alpha?:number;inspectionKey?:string}[];arrowIndices?:number[];bars?:FoundationOverlay['bars'];visualMode?:string;hideModel?:boolean;displayOpacity?:Record<string,number>;pathStyles?:string[];selectedComponentId?:string;inspectionKeys?:string[];floorSystem?:boolean;animation?:{basePaths:number[][][];periodSeconds:number}}|null>).detail;
      analysisOverlayActive.current=!!data;foundationMarkersRef.current=[];viewer.scene.canvas.setAttribute("data-floor-system",String(!!data?.floorSystem));if(!data?.floorSystem){viewer.scene.canvas.removeAttribute("data-floor-surface-points");viewer.scene.canvas.removeAttribute("data-engineering-load-points");}
      foundationInspectionRef.current=['foundation-interface','drawing-cad','foundation-integrated','structural-visual'].includes(data?.mode??'');
      connectionInspectionRef.current=!!data;
      for(const entity of dataSourcesRef.current.get('editable-model')?.entities.values??[])if(entity.id.startsWith('platform-dimension:')||entity.id.startsWith('selected-label:'))entity.show=dimensionsVisibleRef.current&&!connectionInspectionRef.current;
      for(const entity of dataSourcesRef.current.get('editable-model')?.entities.values??[])if(entity.id.startsWith('editable:')&&entity.label)entity.label.show=new C.ConstantProperty(!['foundation-interface','drawing-cad','foundation-integrated','structural-visual'].includes(data?.mode??''));
      const ds=getDs(viewer,C,'elastic-results');ds.entities.removeAll();
      if(!data){viewer.scene.canvas.removeAttribute('data-deformation-animation');viewer.scene.canvas.removeAttribute('data-deformation-phase');viewer.scene.canvas.removeAttribute('data-structural-transition');viewer.scene.canvas.removeAttribute('data-engineering-label-boxes');viewer.scene.canvas.removeAttribute('data-structural-mode');viewer.scene.canvas.removeAttribute('data-foundation-mode');viewer.scene.canvas.removeAttribute('data-foundation-label-points');viewer.scene.canvas.removeAttribute('data-foundation-bars');viewer.scene.canvas.removeAttribute('data-elastic-diagram');viewer.scene.canvas.removeAttribute('data-analysis-label');viewer.scene.canvas.removeAttribute('data-analysis-pick-points');viewer.scene.requestRender();return;}
      const frame=C.Transforms.eastNorthUpToFixedFrame(C.Cartesian3.fromDegrees(acceptedPlacement?.longitude??editableModel.origin.lng,acceptedPlacement?.latitude??editableModel.origin.lat,displayElevation));
      const heading=(acceptedPlacement?.heading??editableModel.origin.heading_deg)*Math.PI/180;
      const world=([x,y,z]:number[])=>C.Matrix4.multiplyByPoint(frame,new C.Cartesian3(x*Math.cos(heading)-y*Math.sin(heading),x*Math.sin(heading)+y*Math.cos(heading),z),new C.Cartesian3());
      const paths=data.paths.map(path=>path.map(world));
      const basePaths=data.animation?.basePaths.map(path=>path.map(world)),animationStart=performance.now(),animated=new Set(paths.map((p,i)=>i).filter(i=>basePaths?.[i]?.length===paths[i].length&&paths[i].some((p,j)=>C.Cartesian3.distance(p,basePaths[i][j])>1e-9)));
      viewer.scene.canvas.setAttribute("data-deformation-animation",data.animation?"playing":"paused");
      const animatedPositions=(index:number)=>{const cached=paths[index].map(()=>new C.Cartesian3());return new C.CallbackProperty(()=>{const phase=deformationPhase((performance.now()-animationStart)/1000,data.animation?.periodSeconds);if(index===animated.values().next().value)viewer.scene.canvas.setAttribute("data-deformation-phase",phase.toFixed(3));for(let i=0;i<cached.length;i++)C.Cartesian3.lerp(basePaths![index][i],paths[index][i],phase,cached[i]);return cached;},false);};
      if(data.animation){const request=()=>{if(!document.hidden)viewer.scene.requestRender();};removeAnimationRender=viewer.scene.postRender.addEventListener(request);}
      for(const area of data.polygons??[]){
        const target=area.positions.map(world),base=data.animation&&area.basePositions?.length===target.length?area.basePositions.map(world):undefined,cached=target.map(()=>new C.Cartesian3()),hierarchy=new C.PolygonHierarchy(cached);
        const animatedHierarchy=base?new C.CallbackProperty(()=>{const phase=deformationPhase((performance.now()-animationStart)/1000,data.animation?.periodSeconds);for(let i=0;i<cached.length;i++)C.Cartesian3.lerp(base[i],target[i],phase,cached[i]);return hierarchy;},false):new C.PolygonHierarchy(target);
        ds.entities.add({properties:{editableComponentId:area.componentId,foundationCheckKey:area.inspectionKey,engineeringPickPriority:data.floorSystem?10:0},polygon:{hierarchy:animatedHierarchy,perPositionHeight:true,material:C.Color.fromCssColorString(area.color).withAlpha(area.alpha??.42),outline:!(data.mode==='structural-visual'&&data.visualMode==='forces'),outlineColor:C.Color.WHITE}});
      }
      const pathMaterial=(index:number)=>{const color=C.Color.fromCssColorString(data.colors?.[index]??(data.mode==='deformation'?'#60a5fa':data.mode==='moment'?'#ff8b5c':'#53cfff'));return ['reference','diagram-dashed'].includes(data.pathStyles?.[index]??'')?new C.PolylineDashMaterialProperty({color,dashLength:data.pathStyles?.[index]==='reference'?12:20}):color;};
      for(const [index,positions] of paths.entries())ds.entities.add({properties:{editableComponentId:data.componentIds?.[index],foundationCheckKey:data.inspectionKeys?.[index],engineeringPickPriority:data.floorSystem?20:0},polyline:{positions:animated.has(index)?animatedPositions(index):positions,arcType:C.ArcType.NONE,width:data.pathStyles?.[index]==='reference'?2:data.pathStyles?.[index]==='ordinate'?1.5:data.mode==='structural-visual'?5:6,material:(data.mode==='loads'||data.arrowIndices?.includes(index))?new C.PolylineArrowMaterialProperty(C.Color.fromCssColorString(data.floorSystem?(data.colors?.[index]??'#ffe18a'):'#ffe18a')):pathMaterial(index),depthFailMaterial:pathMaterial(index)}});
      if(data.mode==='connections'||data.mode==='foundation-interface'||data.mode==='drawing-cad'||data.overlayThroughSolids||['deformation','axial','shear','moment','reactions','loads'].includes(data.mode)){
        const instances=paths.map((positions,index)=>({positions,index})).filter(({positions,index})=>!animated.has(index)&&!['reference','ordinate','diagram-dashed'].includes(data.pathStyles?.[index]??'')&&positions.length>1&&positions.some((p,i)=>i>0&&C.Cartesian3.distance(p,positions[i-1])>1e-9)).map(({positions,index})=>new C.GeometryInstance({geometry:new C.PolylineGeometry({positions,width:5,arcType:C.ArcType.NONE,vertexFormat:C.PolylineColorAppearance.VERTEX_FORMAT}),attributes:{color:C.ColorGeometryInstanceAttribute.fromColor(C.Color.fromCssColorString(data.colors?.[index]??(data.mode==='deformation'?'#60a5fa':data.mode==='moment'?'#ff8b5c':data.mode==='loads'?'#ffe18a':'#53cfff')))},id:{properties:new C.PropertyBag({editableComponentId:data.componentIds?.[index],foundationCheckKey:data.inspectionKeys?.[index],engineeringPickPriority:data.floorSystem?20:0})}}));
        connectionOverlay=viewer.scene.primitives.add(new C.Primitive({geometryInstances:instances,appearance:new C.PolylineColorAppearance({translucent:['rc-flexure-layout','foundation-integrated'].includes(data.mode),renderState:{depthTest:{enabled:false},depthMask:false}}),asynchronous:false}));
      }
      if(data.bars?.length){
        const instances=data.bars.map(bar=>{
          const start=world(bar.start),end=world(bar.end),direction=C.Cartesian3.normalize(C.Cartesian3.subtract(end,start,new C.Cartesian3()),new C.Cartesian3()),length=C.Cartesian3.distance(start,end);
          const dot=Math.max(-1,Math.min(1,C.Cartesian3.dot(C.Cartesian3.UNIT_Z,direction))),axis=C.Cartesian3.cross(C.Cartesian3.UNIT_Z,direction,new C.Cartesian3());
          const rotation=C.Cartesian3.magnitude(axis)>1e-9?C.Quaternion.fromAxisAngle(C.Cartesian3.normalize(axis,axis),Math.acos(dot)):dot<0?C.Quaternion.fromAxisAngle(C.Cartesian3.UNIT_X,Math.PI):C.Quaternion.IDENTITY;
          return new C.GeometryInstance({geometry:new C.CylinderGeometry({length,topRadius:bar.radius,bottomRadius:bar.radius,slices:12,vertexFormat:C.PerInstanceColorAppearance.VERTEX_FORMAT}),modelMatrix:C.Matrix4.fromRotationTranslation(C.Matrix3.fromQuaternion(rotation),C.Cartesian3.midpoint(start,end,new C.Cartesian3())),attributes:{color:C.ColorGeometryInstanceAttribute.fromColor(C.Color.fromCssColorString(bar.color))},id:{properties:new C.PropertyBag({editableComponentId:bar.componentId,foundationCheckKey:bar.inspectionKey})}});
        });
        barOverlay=viewer.scene.primitives.add(new C.Primitive({geometryInstances:instances,appearance:new C.PerInstanceColorAppearance({closed:true,translucent:true,renderState:{depthTest:{enabled:false},depthMask:false}}),asynchronous:false}));
      }
      const markerEntities=(data.nodeMarkers??[]).map(marker=>ds.entities.add({position:world(marker.position),properties:{editableComponentId:marker.componentId,foundationCheckKey:marker.inspectionKey,engineeringPickPriority:data.floorSystem?30:0},point:{pixelSize:8,color:C.Color.YELLOW,outlineColor:C.Color.BLACK,outlineWidth:1,disableDepthTestDistance:Infinity},label:{text:marker.name,font:'11px sans-serif',showBackground:true,pixelOffset:new C.Cartesian2(12,marker.name.startsWith('Beam')?-28:14),disableDepthTestDistance:Infinity}}));
      if(paths[0]?.length&& !data.nodeMarkers)ds.entities.add({position:paths[0][paths[0].length-1],label:{text:data.label,font:'13px sans-serif',showBackground:true,pixelOffset:new C.Cartesian2(0,-65),disableDepthTestDistance:Infinity}});
      const all=[...paths.flat(),...(data.fitPoints??[]).map(world),...(data.mode==='structural-visual'?(data.polygons??[]).flatMap(p=>p.positions.map(world)):[])];if(all.length&&(data.fit!==false||data.assistantCommand)){const bounds=C.BoundingSphere.fromPoints(all);++sandboxFlightGeneration.current;viewer.camera.cancelFlight();sandboxCameraReady.current=true;const target=data.focus?world(data.focus):bounds.center;
        if(data.mode==='structural-visual'||data.mode==='foundation-integrated'){
          const range=data.mode==='foundation-integrated'?(data.fitRange??Math.max(bounds.radius*3.4,12)):data.fitRange?data.fitRange*.88:structuralFitRange(bounds.radius,viewer.scene.canvas.clientWidth/viewer.scene.canvas.clientHeight,viewer.camera.frustum.fovy??Math.PI/3);
          viewer.scene.canvas.setAttribute('data-structural-transition','framing');
          const ready=()=>{if(!viewer.isDestroyed()){viewer.scene.canvas.setAttribute('data-structural-transition','ready');viewer.scene.requestRender();}};
          viewer.camera.flyToBoundingSphere(new C.BoundingSphere(target,bounds.radius),{duration:.5,complete:ready,cancel:ready,offset:new C.HeadingPitchRange(heading+(data.fitHeadingOffset??Math.PI),C.Math.toRadians(data.fitPitch??-18),range)});
        }else{viewer.camera.lookAt(data.focus?world(data.focus):bounds.center,new C.HeadingPitchRange(heading+(data.fitHeadingOffset??Math.PI),C.Math.toRadians(data.fitPitch??(data.mode==='connections'?-20:data.mode==='slab-transfer'?-32:data.mode==='foundation-interface'?-32:-18)),data.fitRange??Math.max(bounds.radius*3.4,12)));viewer.camera.lookAtTransform(C.Matrix4.IDENTITY);}
      }
      if(data.mode==='structural-visual')viewer.scene.canvas.setAttribute('data-structural-mode',data.visualMode??'');else viewer.scene.canvas.removeAttribute('data-structural-mode');
      if(data.visualMode){
        foundationMarkersRef.current=(data.nodeMarkers??[]).filter(marker=>marker.inspectionKey).map(marker=>({position:world(marker.position),name:marker.name,key:marker.inspectionKey!}));
        const projectLabels=()=>{const points=foundationMarkersRef.current.map(marker=>{const point=C.SceneTransforms.worldToWindowCoordinates(viewer.scene,marker.position);return point?{key:marker.key,x:point.x+12,y:point.y+14}:null;});const json=JSON.stringify(points);if(viewer.scene.canvas.getAttribute('data-foundation-label-points')!==json)viewer.scene.canvas.setAttribute('data-foundation-label-points',json);};
        let lastLayout='';
        const labelMeasure=window.document.createElement('canvas').getContext('2d');if(labelMeasure)labelMeasure.font='12px sans-serif';
        const projectStructuralLabels=()=>{
          if(viewer.scene.canvas.getAttribute('data-structural-transition')==='framing'){for(const entity of markerEntities)if(entity.label)entity.label.show=new C.ConstantProperty(false);foundationMarkersRef.current=[];lastLayout='';viewer.scene.canvas.setAttribute('data-engineering-label-boxes','[]');viewer.scene.canvas.setAttribute('data-foundation-label-points','[]');return;}
                    if(data.floorSystem){
            const surfaces=(data.polygons??[]).filter((p,i,all)=>p.inspectionKey&&p.positions.length===4&&all.findIndex(q=>q.inspectionKey===p.inspectionKey)===i).flatMap(p=>{const point=p.positions[0].map((_,i)=>p.positions[0][i]*.49+p.positions[1][i]*.21+p.positions[2][i]*.09+p.positions[3][i]*.21),screen=C.SceneTransforms.worldToWindowCoordinates(viewer.scene,world(point));return screen?[{key:p.inspectionKey,x:screen.x,y:screen.y}]:[];});viewer.scene.canvas.setAttribute('data-floor-surface-points',JSON.stringify(surfaces));
            const loads=paths.flatMap((path,i)=>data.inspectionKeys?.[i]?.startsWith('load:')?(()=>{const point=C.SceneTransforms.worldToWindowCoordinates(viewer.scene,C.Cartesian3.midpoint(path[0],path.at(-1)!,new C.Cartesian3()));return point?[{key:data.inspectionKeys[i],x:point.x,y:point.y}]:[];})():[]);viewer.scene.canvas.setAttribute('data-engineering-load-points',JSON.stringify(loads));
          }
          const markers=data.nodeMarkers??[],screen=markers.map((marker,index)=>{const point=C.SceneTransforms.worldToWindowCoordinates(viewer.scene,world(marker.position));const text=engineeringLabelText(marker.name,marker.componentId===data.selectedComponentId);return point?{key:String(index),x:Math.round(point.x),y:Math.round(point.y),width:Math.ceil(Math.max(...text.split('\n').map(t=>labelMeasure?.measureText(t).width??t.length*7)))+20,height:text.split('\n').length*18+16,priority:marker.componentId===data.selectedComponentId,text,marker}:null;}).filter((p):p is NonNullable<typeof p>=>!!p);
          const obstacles=data.visualMode==='forces'?paths.flatMap((path,index)=>data.pathStyles?.[index]?.startsWith('diagram')?path.slice(1).flatMap((end,i)=>{const a=C.SceneTransforms.worldToWindowCoordinates(viewer.scene,path[i]),b=C.SceneTransforms.worldToWindowCoordinates(viewer.scene,end);return a&&b?[{x:Math.min(a.x,b.x)-10,y:Math.min(a.y,b.y)-10,width:Math.abs(a.x-b.x)+20,height:Math.abs(a.y-b.y)+20}]:[];}):[]):[];
          const layout=layoutEngineeringLabels(screen,viewer.scene.canvas.clientWidth,viewer.scene.canvas.clientHeight,obstacles),signature=JSON.stringify(layout);if(signature===lastLayout)return;lastLayout=signature;
          for(const [index,entity]of markerEntities.entries()){const item=layout.find(l=>l.key===String(index)),base=screen.find(l=>l.key===String(index));if(!entity.label)continue;entity.label.show=new C.ConstantProperty(!!item);if(item&&base){entity.label.text=new C.ConstantProperty(base.text);entity.label.font=new C.ConstantProperty('12px sans-serif');entity.label.horizontalOrigin=new C.ConstantProperty(C.HorizontalOrigin.LEFT);entity.label.verticalOrigin=new C.ConstantProperty(C.VerticalOrigin.TOP);entity.label.pixelOffset=new C.ConstantProperty(new C.Cartesian2(item.x-base.x,item.y-base.y));}}
          foundationMarkersRef.current=screen.map(p=>{const b=layout.find(l=>l.key===p.key);return {position:world(p.marker.position),name:p.marker.name,key:p.marker.inspectionKey??'',box:b?{x:b.x,y:b.y,width:b.width,height:b.height}:{x:p.x-5,y:p.y-5,width:10,height:10}};});
          viewer.scene.canvas.setAttribute('data-engineering-label-boxes',JSON.stringify(layout.map(l=>({x:l.x,y:l.y,width:l.width,height:l.height}))));
          viewer.scene.canvas.setAttribute('data-foundation-label-points',JSON.stringify(layout.map(l=>({key:markers[Number(l.key)].inspectionKey,x:l.x+l.width/2,y:l.y+l.height/2}))));viewer.scene.requestRender();
        };
        const project=data.mode==='structural-visual'?projectStructuralLabels:projectLabels;project();removeLabelProjection=viewer.scene.postRender.addEventListener(project);
        viewer.scene.canvas.setAttribute('data-foundation-mode',data.visualMode);viewer.scene.canvas.setAttribute('data-foundation-bars',String(data.bars?.length??0));
      }

      viewer.scene.canvas.setAttribute('data-analysis-pick-points',JSON.stringify(paths.map((path,index)=>{const point=C.SceneTransforms.worldToWindowCoordinates(viewer.scene,data.mode==='drawing-cad'?C.Cartesian3.midpoint(path[0],path.at(-1)!,new C.Cartesian3()):path[Math.floor(path.length/4)]);return point?{componentId:data.componentIds?.[index],x:point.x,y:point.y}:null;})));viewer.scene.canvas.setAttribute('data-elastic-diagram',data.mode);viewer.scene.canvas.setAttribute('data-analysis-label',data.label);viewer.scene.requestRender();
      if(data.assistantCommand){const command=data.assistantCommand;
        if(command.projectId!==editableModel.project_id||command.revisionId!==modelRevisionId||!((data.paths?.length??0)+(data.polygons?.length??0)+(data.nodeMarkers?.length??0))){outcome(command,false,'This saved mode has no supported visual geometry. No completion is claimed.');return;}
        const remove=viewer.scene.postRender.addEventListener(()=>{if(connectionOverlay&&!connectionOverlay.ready)return;remove();clearTimeout(timer);viewer.canvas.dataset.assistantResult=JSON.stringify({projectId:command.projectId,revisionId:command.revisionId,resultId:command.resultIdentity?.id,method:command.resultIdentity?.method,loadCase:command.loadCase,mode:command.mode});outcome(command,true,`Displayed saved result #${command.resultIdentity?.id} · ${command.resultIdentity?.method} · ${command.loadCase} · ${command.mode}. No calculation was run.`);});
        const timer=window.setTimeout(()=>{remove();outcome(command,false,'The result renderer did not confirm this display.');},7000);
      }
    };
    draw(new CustomEvent('geoai:elastic-results',{detail:elasticResults}));
    return()=>{removeAnimationRender?.();removeLabelProjection?.();foundationMarkersRef.current=[];if(!viewer.isDestroyed()){getDs(viewer,C,'elastic-results').entities.removeAll();if(connectionOverlay)viewer.scene.primitives.remove(connectionOverlay);if(barOverlay)viewer.scene.primitives.remove(barOverlay);}};
  },[loaded,editableModel,acceptedPlacement,displayElevation,elasticResults,modelRevisionId]);
  useEffect(()=>{
    const viewer=viewerRef.current,C=cesiumRef.current;
    if(!loaded || !viewer || !C || !editableModel) return;
    if(effectiveClip.mode !== "terrain") return;
    const previous=viewer.scene.globe.clippingPlanes;
    const clipping=new C.ClippingPlaneCollection({modelMatrix:C.Transforms.eastNorthUpToFixedFrame(C.Cartesian3.fromDegrees(editableModel.origin.lng,editableModel.origin.lat,displayElevation)),planes:[new C.ClippingPlane(new C.Cartesian3(1,0,0),-effectiveClip.value)],edgeWidth:1});
    viewer.scene.globe.clippingPlanes=clipping;
    viewer.scene.requestRender();
    return ()=>{if(!viewer.isDestroyed()){viewer.scene.globe.clippingPlanes=previous;viewer.scene.requestRender();}};
  },[loaded,effectiveClip,editableModel,displayElevation]);

  useEffect(() => {
    const viewer = viewerRef.current, C = cesiumRef.current;
    if (!loaded || !viewer || !C || !editableModel) return;
    const ds = getDs(viewer, C, "cutaway-ghost");
    ds.entities.removeAll();
    if (!previewClip || previewClip.mode === "off") {
      viewer.scene.requestRender();
      return;
    }
    const lng = acceptedPlacement?.longitude ?? (editableModel.origin.lng !== 0 || editableModel.origin.lat !== 0 ? editableModel.origin.lng : centerLng);
    const lat = acceptedPlacement?.latitude ?? (editableModel.origin.lng !== 0 || editableModel.origin.lat !== 0 ? editableModel.origin.lat : centerLat);
    const enu = C.Transforms.eastNorthUpToFixedFrame(C.Cartesian3.fromDegrees(lng, lat, displayElevation));
    const toW = (x: number, y: number, z: number) => C.Matrix4.multiplyByPoint(enu, new C.Cartesian3(x, y, z), new C.Cartesian3());
    const [minX, maxX] = editableBounds.x;
    const [minY, maxY] = editableBounds.y;
    const [minZ, maxZ] = editableBounds.z;
    const corners = (() => {
      if (previewClip.mode === "horizontal") {
        return [toW(minX, minY, previewClip.value), toW(maxX, minY, previewClip.value), toW(maxX, maxY, previewClip.value), toW(minX, maxY, previewClip.value)];
      }
      if (previewClip.mode === "oblique") {
        const n = obliqueNormalEnu(previewClip.azimuthDeg ?? 0, previewClip.pitchDeg ?? 0, false);
        const cx = (minX + maxX) * 0.5 + n.x * previewClip.value;
        const cy = (minY + maxY) * 0.5 + n.y * previewClip.value;
        const cz = (minZ + maxZ) * 0.5 + n.z * previewClip.value;
        const refUp = Math.abs(n.z) < 0.9 ? { x: 0, y: 0, z: 1 } : { x: 1, y: 0, z: 0 };
        // u = cross(refUp, n), normalized
        const ux = refUp.y * n.z - refUp.z * n.y;
        const uy = refUp.z * n.x - refUp.x * n.z;
        const uz = refUp.x * n.y - refUp.y * n.x;
        const uLen = Math.hypot(ux, uy, uz) || 1;
        const u = [ux / uLen, uy / uLen, uz / uLen];
        const vx = n.y * u[2] - n.z * u[1];
        const vy = n.z * u[0] - n.x * u[2];
        const vz = n.x * u[1] - n.y * u[0];
        const halfSpan = Math.max(Math.abs(maxX - minX), Math.abs(maxY - minY), Math.abs(maxZ - minZ), 20) * 0.6;
        return [
          toW(cx - (u[0] + vx) * halfSpan, cy - (u[1] + vy) * halfSpan, cz - (u[2] + vz) * halfSpan),
          toW(cx + (u[0] - vx) * halfSpan, cy + (u[1] - vy) * halfSpan, cz + (u[2] - vz) * halfSpan),
          toW(cx + (u[0] + vx) * halfSpan, cy + (u[1] + vy) * halfSpan, cz + (u[2] + vz) * halfSpan),
          toW(cx + (-u[0] + vx) * halfSpan, cy + (-u[1] + vy) * halfSpan, cz + (-u[2] + vz) * halfSpan),
        ];
      }
      return [toW(previewClip.value, minY, minZ), toW(previewClip.value, maxY, minZ), toW(previewClip.value, maxY, maxZ), toW(previewClip.value, minY, maxZ)];
    })();
    ds.entities.add({
      polygon: {
        hierarchy: new C.PolygonHierarchy(corners),
        material: C.Color.CYAN.withAlpha(0.24),
        outline: true,
        outlineColor: C.Color.CYAN.withAlpha(0.9),
        perPositionHeight: true,
      },
    });
    viewer.scene.requestRender();
    return () => {
      if (!viewer.isDestroyed()) {
        getDs(viewer, C, "cutaway-ghost").entities.removeAll();
        viewer.scene.requestRender();
      }
    };
  }, [loaded, previewClip, editableModel, acceptedPlacement, centerLng, centerLat, displayElevation, editableBounds]);


  useEffect(() => {
    const viewer = viewerRef.current;
    const Cesium = cesiumRef.current;
    const unresolvedPreview = acceptedPlacement?.status === "REVIEW_REQUIRED" && acceptedPlacement.elevation === null;
    if (!loaded || !viewer || !Cesium || !terrainReady || localSandbox || (acceptedPlacement && !unresolvedPreview) || (editableModel?.origin.elevation_m ?? 0) !== 0) return;
    let cancelled = false;
    void sampleTerrainHeightM(Cesium, viewer.terrainProvider, previewLng, previewLat).then((height) => {
      if (!cancelled && !viewer.isDestroyed()) setContextGround({ lng: previewLng, lat: previewLat, epoch: terrainEpoch, height });
    });
    return () => { cancelled = true; };
  }, [loaded, terrainReady, terrainEpoch, previewLng, previewLat, localSandbox, acceptedPlacement, editableModel?.origin.elevation_m]);

  useEffect(() => {
    if (localSandbox || !placementProjectId) return;
    let cancelled = false;
    api.get<{ active_version_id: number | null; versions: { id: number; state: string; ion_asset_id: number; coverage: GeoJSONGeometry }[] }>(`/api/projects/${placementProjectId}/engineering/terrain-datasets`).then((result) => {
      if (!cancelled) setProjectTerrain(result.versions.find((v) => v.id === result.active_version_id) ?? null);
    }).catch(() => { if (!cancelled) setProjectTerrain(null); });
    return () => { cancelled = true; };
  }, [placementProjectId, localSandbox, terrainRetry]);
  useEffect(() => {
    if (localSandbox || !placementProjectId || !modelRevisionId) return;
    let cancelled = false;
    api.get<{ placement: typeof acceptedPlacement }>(`/api/projects/${placementProjectId}/engineering/placements/${modelRevisionId}`).then((result) => {
      if (!cancelled) setAcceptedPlacement(result.placement);
    }).catch(() => { if (!cancelled) setAcceptedPlacement(null); });
    return () => { cancelled = true; };
  }, [placementProjectId, modelRevisionId, localSandbox]);

  const isBuildingModel = editableModel?.project_type === "building";
  const fitProject = useCallback((mode: "structure" | "all" = "structure") => {
    const viewer = viewerRef.current;
    const Cesium = cesiumRef.current;
    if (!viewer || !Cesium || !loaded) return;
    const now = Cesium.JulianDate.now();
    const editable = dataSourcesRef.current.get("editable-model")?.entities.values ?? [];
    const points = editable
      .filter((entity: { id?: string; position?: { getValue?: (date: unknown) => unknown } }) => String(entity.id ?? "").startsWith("editable:"))
      .map((entity: { position?: { getValue?: (date: unknown) => unknown } }) => entity.position?.getValue?.(now))
      .filter(Boolean);
    const mainModel = modelsRef.current.main;
    const excavModel = modelsRef.current.excav;
    const mainSphere = mainModel?.ready ? mainModel.boundingSphere : undefined;
    const excavSphere = excavModel?.ready ? excavModel.boundingSphere : undefined;
    const alignmentPoints = alignment?.type === "LineString"
      ? Cesium.Cartesian3.fromDegreesArray((alignment.coordinates as [number, number][]).flat())
      : [];
    let sphere = sandboxBounds.current ?? (points.length
      ? Cesium.BoundingSphere.fromPoints(points)
      : mainSphere ?? excavSphere ?? (alignmentPoints.length ? Cesium.BoundingSphere.fromPoints(alignmentPoints) : null));
    // Legacy models and centerlines can be at ellipsoid height zero, beneath terrain.
    // Frame them from the terrain surface so the camera never flies underground.
    if (sphere && !modelView && !localSandbox && !undergroundView) {
      const location = Cesium.Cartographic.fromCartesian(sphere.center);
      if (location) {
        const ground = viewer.scene.globe.getHeight(location);
        if (Number.isFinite(ground) && ground > 0.01 && location.height < ground) {
          sphere = new Cesium.BoundingSphere(Cesium.Cartesian3.fromRadians(location.longitude, location.latitude, ground), sphere.radius);
        }
        if (viewer.terrainProvider) {
          const targetLoc = Cesium.Cartographic.clone(location);
          const baseRadius = sphere.radius;
          const terrainFlight = sandboxFlightGeneration.current;
          void Cesium.sampleTerrainMostDetailed(viewer.terrainProvider, [targetLoc]).then((sampled: Array<{ height?: number }>) => {
            if (terrainFlight !== sandboxFlightGeneration.current) return;
            const h = sampled?.[0]?.height;
            if (!viewer.isDestroyed() && Number.isFinite(h) && location.height < (h as number) - 1) {
              setContextGround((prev) => prev?.height != null && prev.height >= (h as number) - 1 ? prev : { lng: previewLng, lat: previewLat, epoch: terrainEpoch, height: h as number });
              const lifted = new Cesium.BoundingSphere(Cesium.Cartesian3.fromRadians(location.longitude, location.latitude, h), baseRadius);
              viewer.camera.flyToBoundingSphere(lifted, {
                offset: new Cesium.HeadingPitchRange(alignmentBearing(alignment ?? null) + 0.45, Cesium.Math.toRadians(-28), Math.max(baseRadius * 3.4, isBuildingModel ? 12 : 280)),
                duration: 0.6,
              });
              viewer.scene.requestRender();
            }
          }).catch(() => undefined);
        }
      } else sphere = null;
    }
    if (sphere) {
      const flight = ++sandboxFlightGeneration.current;
      if (localSandbox) {
        sandboxCameraReady.current = false;
        delete viewer.scene.canvas.dataset.sandboxReady;
      }
      const heading=alignmentBearing(alignment ?? null)+0.45,pitch=Cesium.Math.toRadians(-28);
      const framed=(modelView||localSandbox) ? frameEntities(Cesium,editable,sphere,heading,pitch,Number((viewer.camera.frustum as {fovy?:number}).fovy ?? Math.PI/3),viewer.canvas.clientWidth/Math.max(1,viewer.canvas.clientHeight),mode==='structure' ? entity=>!!entity.properties?.getValue(now)?.structuralPresentation : undefined) : null;
      viewer.camera.flyToBoundingSphere(framed?.sphere ?? sphere, {
        offset: new Cesium.HeadingPitchRange(alignmentBearing(alignment ?? null) + 0.45, Cesium.Math.toRadians(-28), framed ? framed.range : Math.max(sphere.radius*3.4,isBuildingModel ? 12 : 280)),
        duration: 0.9,
        complete: () => {
          if (flight !== sandboxFlightGeneration.current || viewer.isDestroyed?.()) return;
          sandboxCameraReady.current = true;
          if (localSandbox) viewer.scene.canvas.dataset.sandboxReady = "true";
        },
        cancel: () => {
          if (flight === sandboxFlightGeneration.current) sandboxCameraReady.current = false;
        },
      });
      return;
    }
    const hasExplicitSite = Boolean(boundary || alignment || modelUrl || previewLat != null || previewLng != null || localSandbox);
    if (hasExplicitSite && !initialEarthFlown.current) {
      initialEarthFlown.current = true;
      viewer.camera.setView({
        destination: Cesium.Cartesian3.fromDegrees(centerLng, centerLat, 18_500_000),
        orientation: { heading: 0, pitch: Cesium.Math.toRadians(-90) },
      });
      viewer.camera.flyTo({
        destination: Cesium.Cartesian3.fromDegrees(centerLng, centerLat - 0.0035, 1250),
        orientation: { heading: alignmentBearing(alignment ?? null), pitch: Cesium.Math.toRadians(-58) },
        duration: 2.6,
      });
      return;
    }
    viewer.camera.flyTo({
      destination: hasExplicitSite
        ? Cesium.Cartesian3.fromDegrees(centerLng, centerLat - 0.0035, 1250)
        : Cesium.Cartesian3.fromDegrees(centerLng, centerLat, 18_500_000),
      orientation: hasExplicitSite
        ? { heading: alignmentBearing(alignment ?? null), pitch: Cesium.Math.toRadians(-58) }
        : { heading: 0, pitch: Cesium.Math.toRadians(-90) },
      duration: 1.2,
    });
  }, [alignment, boundary, centerLat, centerLng, loaded, localSandbox, modelUrl, isBuildingModel, undergroundView, modelView, previewLat, previewLng, terrainEpoch]);

  const fitCurrentView = useEffectEvent(() => fitProject());

  useEffect(() => {
    const viewer = viewerRef.current, C = cesiumRef.current;
    if (!loaded || !viewer || !C || viewer.isDestroyed()) return;
    viewer.scene.globe.show = !modelView;
    if (viewer.scene.skyAtmosphere) viewer.scene.skyAtmosphere.show = !modelView;
    if (viewer.scene.skyBox) viewer.scene.skyBox.show = !modelView;
    viewer.scene.backgroundColor = modelView
      ? C.Color.fromCssColorString(deviceDarkMode ? "#18191C" : "#F8FAFC")
      : C.Color.fromCssColorString(
          getComputedStyle(document.documentElement).getPropertyValue("--viewport-background").trim() ||
            (deviceDarkMode ? "#18191C" : "#F8FAFC"),
        );
    viewer.scene.screenSpaceCameraController.enableCollisionDetection =
      !modelView && !undergroundView && useProjectStore.getState().groundOpacity >= 1;
    for (const [key, source] of dataSourcesRef.current) {
      if (["roads", "buildings", "water", "pipeline", "construction", "project", "labels", "spatial-hazards", "boundary", "alignment", "grading", "flood"].includes(key)) {
        source.show = !modelView;
      }
    }

    // Studio ground reference grid for Isolated 3D Model View
    const gridKey = "model-studio-grid";
    const existingGrid = dataSourcesRef.current.get(gridKey);
    if (modelView && showGridHelper) {
      const ds = existingGrid ?? new C.CustomDataSource(gridKey);
      if (!existingGrid) {
        dataSourcesRef.current.set(gridKey, ds);
        void viewer.dataSources.add(ds);
      }
      ds.entities.removeAll();
      const sphere = sandboxBounds.current;
      const centerCarto = sphere ? C.Cartographic.fromCartesian(sphere.center) : null;
      const lng = centerCarto ? C.Math.toDegrees(centerCarto.longitude) : previewLng;
      const lat = centerCarto ? C.Math.toDegrees(centerCarto.latitude) : previewLat;
      const baseAlt = centerCarto ? Math.max(0, centerCarto.height - (sphere?.radius ?? 10) * 0.45) : (contextGround?.height ?? 0);
      const halfSpanM = Math.max(24, Math.min(240, Math.ceil(((sphere?.radius ?? 20) * 2.2) / 10) * 10));
      const stepM = halfSpanM <= 40 ? 4 : halfSpanM <= 100 ? 10 : 20;
      const origin = C.Cartesian3.fromDegrees(lng, lat, baseAlt);
      const enuToFixed = C.Transforms.eastNorthUpToFixedFrame(origin);
      const toFixed = (e: number, n: number) =>
        C.Matrix4.multiplyByPoint(enuToFixed, new C.Cartesian3(e, n, -0.04), new C.Cartesian3());
      const minorColor = C.Color.fromCssColorString(deviceDarkMode ? "#353A42" : "#CBD5E1").withAlpha(
        deviceDarkMode ? 0.65 : 0.75,
      );
      const majorColor = C.Color.fromCssColorString(deviceDarkMode ? "#75D4C5" : "#0F766E").withAlpha(
        deviceDarkMode ? 0.75 : 0.65,
      );
      for (let v = -halfSpanM; v <= halfSpanM; v += stepM) {
        const isAxis = v === 0;
        const mat = isAxis ? majorColor : minorColor;
        const width = isAxis ? 1.5 : 1;
        ds.entities.add({ polyline: { positions: [toFixed(-halfSpanM, v), toFixed(halfSpanM, v)], width, material: mat } });
        ds.entities.add({ polyline: { positions: [toFixed(v, -halfSpanM), toFixed(v, halfSpanM)], width, material: mat } });
      }
      ds.show = true;
    } else if (existingGrid) {
      existingGrid.show = false;
    }

    viewer.scene.requestRender();
  }, [loaded, modelView, showGridHelper, undergroundView, previewLat, previewLng, contextGround, deviceDarkMode]);

  useEffect(() => {
    if (loaded && sandboxBounds.current) fitCurrentView();
  }, [loaded, modelView, undergroundView]);

  useEffect(() => {
    const onFit = () => fitProject();
    const presentation = (event: Event) => { setModelView((event as CustomEvent<string>).detail === "model"); };
    window.addEventListener("geoai:fit-project", onFit);
    window.addEventListener("geoai:presentation", presentation);
    return () => { window.removeEventListener("geoai:fit-project", onFit); window.removeEventListener("geoai:presentation", presentation); };
  }, [fitProject]);

  useEffect(()=>{
    const viewer=viewerRef.current;
    if(!loaded||!viewer)return;
    const camera=(event:Event)=>{
      const command=(event as CustomEvent<WorkspaceCommand>).detail;
      if(command.operation!=='switch_workspace_view')return;
      if(command.projectId!==editableModel?.project_id||command.revisionId!==modelRevisionId||!['model','site'].includes(command.view||'')){outcome(command,false,'Viewer source does not match.');return;}
      const desired=command.view==='model';setModelView(desired);
      const remove=viewer.scene.postRender.addEventListener(()=>{if(modelViewRef.current===desired){remove();clearTimeout(timer);outcome(command,true,`Switched to ${command.view} view.`);}});
      const timer=window.setTimeout(()=>{remove();outcome(command,false,'The viewer did not confirm the presentation.');},7000);viewer.scene.requestRender();
    };
    window.addEventListener('geoai:workspace-camera',camera);
    const removeError=viewer.scene.renderError.addEventListener((_scene:unknown,failure:unknown)=>setError(`3D rendering failed: ${failure instanceof Error?failure.message:'graphics context unavailable'}`));
    return()=>{window.removeEventListener('geoai:workspace-camera',camera);removeError();};
  },[loaded,editableModel?.project_id,modelRevisionId,fitProject]);
  useEffect(() => {
    basemapRef.current = basemap;
  }, [basemap]);

  const visibility = useMemo(
    () =>
      useModelLayers
        ? modelLayerVisibility(modelLayers)
        : { showProjectModel: layers.projectModel, showExcavation: layers.excavation },
    [useModelLayers, modelLayers, layers.projectModel, layers.excavation],
  );

  // Semantic editable components are rendered as individual Cesium entities so
  // picking, visibility, materials, and engineering transforms stay deterministic.
  useEffect(() => {
    const viewer = viewerRef.current;
    const Cesium = cesiumRef.current;
    if (!viewer || !Cesium || !loaded) return;
    const ds = getDs(viewer, Cesium, "editable-model");
    ds.entities.removeAll();
    viewer.canvas.dataset.sandboxReady="false";
    delete viewer.canvas.dataset.modelProject;
    delete viewer.canvas.dataset.modelScenario;
    delete viewer.canvas.dataset.modelRevision;
    if (!editableModel) return;
    if (
      (projectId != null && editableModel.project_id !== projectId) ||
      (scenarioId != null && editableModel.scenario_id !== scenarioId)
    ) {
      return;
    }
    let cancelled = false;
    let sandboxCollection: import("cesium").PrimitiveCollection | null = null;
    let removePostRender: (() => void) | null = null;
    let pickCandidates: import("cesium").Entity[] | null = null;
    const removePickInvalidation = ds.entities.collectionChanged.addEventListener(() => { pickCandidates = null; });
    const removePickPoints = viewer.scene.postRender.addEventListener(() => {
      // Edge entities have no position. Cache only projected component anchors.
      const candidates: import("cesium").Entity[] = pickCandidates ?? ds.entities.values.filter((entity: import("cesium").Entity) => Boolean(entity.position && entity.properties?.editableComponentId));
      pickCandidates = candidates;
      if (candidates.length === 0) {
        if (viewer.canvas.dataset.componentPickPoints !== "{}") {
          viewer.canvas.dataset.componentPickPoints = "{}";
        }
        return;
      }
      const points: Record<string, {x:number;y:number}> = {};
      for (const entity of candidates) {
        const id = entity.properties?.getValue(viewer.clock.currentTime)?.editableComponentId;
        const position = entity.position?.getValue(viewer.clock.currentTime);
        const point = position && Cesium.SceneTransforms.worldToWindowCoordinates(viewer.scene, position);
        if (id && point) points[id] = {x:point.x,y:point.y};
      }
      viewer.canvas.dataset.componentPickPoints = JSON.stringify(points);
      if(viewer.canvas.dataset.sandboxReady==='true'&&sandboxCameraReady.current&&!analysisOverlayActive.current){
        const hasVisible=ds.entities.values.some((entity:import("cesium").Entity)=>entity.show&&entity.properties?.getValue(viewer.clock.currentTime)?.editableComponentId);
        const inView=Object.values(points).some(p=>p.x>=0&&p.y>=0&&p.x<=viewer.canvas.clientWidth&&p.y<=viewer.canvas.clientHeight);
        setCameraOutside(hasVisible&&!inView);
      }

    });
    let disposeTransform: (() => void) | undefined;
    let ghostCollection: import("cesium").PrimitiveCollection | undefined;
    let stagedAfterCollection: import("cesium").PrimitiveCollection | undefined;
    let ghostDataSource: import("cesium").CustomDataSource | undefined;
    let stagedAfterDataSource: import("cesium").CustomDataSource | undefined;
    void (async () => {
      const lng = acceptedPlacement?.longitude ?? (editableModel.origin.lng !== 0 || editableModel.origin.lat !== 0 ? editableModel.origin.lng : centerLng);
      const lat = acceptedPlacement?.latitude ?? (editableModel.origin.lng !== 0 || editableModel.origin.lat !== 0 ? editableModel.origin.lat : centerLat);
      const elevation = displayElevation;
      const documentHeading = acceptedPlacement?.heading ?? editableModel.origin.heading_deg;
      // Only an unplaced zero-origin model uses a temporary context-ground preview.
      // Accepted engineering coordinates and the document are never modified.
      const ground = 0;
      if (cancelled) return;
      if (localSandbox || editor || editableModel.components.some(c => c.geometry.kind === "cad_mesh")) {
        const baseDisplayDocument = editor?.platformPreview?.document ?? editableModel;
        const displayDocument = componentPreview ? {...baseDisplayDocument,components:baseDisplayDocument.components.map(c=>c.id===componentPreview.id ? componentPreview:c)} : baseDisplayDocument;
        const renderedDocument = editor?.comparison?.current ?? (localSandbox ? displayDocument : { ...displayDocument, origin: { lng, lat, elevation_m: elevation, heading_deg: documentHeading } });
        const hasCadMeshes =
          renderedDocument.components.some((c) => c.geometry.kind === "cad_mesh") ||
          Boolean(editor?.comparison?.previous.components.some((c) => c.geometry.kind === "cad_mesh"));
        if (hasCadMeshes) {
          await loadCadMeshes(renderedDocument);
          if (editor?.comparison) await loadCadMeshes(editor.comparison.previous);
        }
        if (cancelled) return;
        let geometryError: string | null = null;
        const hasUniversalParts =
          renderedDocument.components.some((c) => Boolean(c.universal)) ||
          Boolean(editor?.comparison?.previous.components.some((c) => Boolean(c.universal)));
        if (hasUniversalParts) {
          try {
            const nativeDetail = renderResolution === "simplified" ? "simplified" : "detailed";
            await loadNativeGeometry(
              renderedDocument.components.filter(c => isComponentDisplayVisible(c, componentVisibilityOverrides, hiddenComponentIds)),
              nativeDetail,
            );
            if (editor?.comparison) await loadNativeGeometry(editor.comparison.previous.components, nativeDetail);
          } catch (error) {
            geometryError = error instanceof Error ? error.message : "Native geometry unavailable";
          }
        }
        if (cancelled) return;
        setCadMeshError(geometryError ? geometryError + " · Showing available previews" : null);
        const primitiveProposal=editor?.platformPreview?.proposal;
        const specialistProposal=editor?.platformPreview?.specialist;
        const visualDocument=specialistProposal?{...renderedDocument,components:renderedDocument.components.map(c=>specialistProposal.added_component_ids.includes(c.id)?{...c,material:{...c.material,color:'#d946ef'}}:c)}:primitiveProposal?renderedDocument:elasticResults?.hideModel ? {...renderedDocument,components:[]} : analysisFocusKey ? {...renderedDocument,components:renderedDocument.components.filter(c=>analysisFocusKey.split('\n').includes(c.id))} : renderedDocument;
        const preview = buildSandboxMapPrimitives(Cesium, ds.entities, visualDocument, selectedComponentIdsRef.current, ground, effectiveClip, false, {...foundationAppearance,...JSON.parse(structuralOpacityKey),...(primitiveProposal?.candidate?{[primitiveProposal.candidate.id]:.55}:{}),...Object.fromEntries((specialistProposal?.added_component_ids??[]).map(id=>[id,.55]))}, xrayMode, simMode === "4d" ? constructionPhaseIndex : null);
        pickMetadataRef.current = preview.pickMetadataMap;
        sandboxPickIndexRef.current = preview.pickIndex;
        viewer.canvas.dataset.largeScene = (preview.pickIndex?.count ?? 0) > 2000 ? "true" : "false";
        for(const entity of ds.entities.values)if(entity.id.startsWith('platform-dimension:')||entity.id.startsWith('selected-label:'))entity.show=dimensionsVisibleRef.current&&!connectionInspectionRef.current;
        for(const entity of ds.entities.values)if(entity.id.startsWith('editable:')&&entity.label)entity.label.show=new Cesium.ConstantProperty(foundationInspectionRef.current===false);
        sandboxCollection = preview.collection;
        sandboxBounds.current = preview.bounds;
        viewer.canvas.dataset.instancedDrawCalls = String(preview.instancedDrawCalls);
        viewer.canvas.dataset.instancedElementCount = String(preview.instancedElementCount);
        useProjectStore.getState().setLodMetrics({
          activeEngine: "cesium",
          instancedDrawCalls: preview.instancedDrawCalls,
          instancedElementCount: preview.instancedElementCount,
          lodTierLabel: LOD_TIER_LABEL_BY_RESOLUTION[renderResolution],
        });
        if (editor?.comparison) {
          afterStructCollectionRef.current = sandboxCollection;
          bindSplitClippingToCollection(
            Cesium,
            sandboxCollection,
            compareActive && compareMode === "split_wipe"
              ? afterClippingPlanesRef.current
              : sectionClippingPlanesRef.current?.enabled
                ? sectionClippingPlanesRef.current
                : null,
            afterClipUniformRef.current,
          );
        } else {
          beforeStructCollectionRef.current = sandboxCollection;
          bindSplitClippingToCollection(
            Cesium,
            sandboxCollection,
            compareActive && compareMode === "split_wipe"
              ? beforeClippingPlanesRef.current
              : sectionClippingPlanesRef.current?.enabled
                ? sectionClippingPlanesRef.current
                : null,
            beforeClipUniformRef.current,
          );
        }
        viewer.scene.primitives.add(sandboxCollection);
        sandboxCollectionRef.current = sandboxCollection;
        sandboxRenderedDocRef.current = renderedDocument;
        setSandboxBuildEpoch((epoch) => epoch + 1);
        const scope = `${renderedDocument.project_id}:${renderedDocument.scenario_id}`;
        if (!localSandbox && !modelViewRef.current && !primitiveProposal && !specialistProposal && preview.bounds &&
          (initialSiteFit.current?.viewer !== viewer || initialSiteFit.current?.scope !== scope)) {
          initialSiteFit.current = { viewer, scope };
          const store = useProjectStore.getState();
          if (store.activeTool === "select" && store.scene3dMeasureTool === "none" && !analysisOverlayActive.current) fitProject();
        }
        if(editor?.comparison){
          preview.collection.show=editor.comparison.mode !== "previous";
          if(editor.comparison.mode !== "current"){
            ghostDataSource=new Cesium.CustomDataSource("revision-ghost");
            void viewer.dataSources.add(ghostDataSource);
            ghostCollection=buildSandboxMapPrimitives(Cesium,ghostDataSource!.entities,editor.comparison.previous,[],0,undefined,true).collection;
            beforeStructCollectionRef.current = ghostCollection;
            bindSplitClippingToCollection(
              Cesium,
              ghostCollection,
              beforeClippingPlanesRef.current,
              beforeClipUniformRef.current,
            );
            viewer.scene.primitives.add(ghostCollection);
          }
        } else if (
          compareActive &&
          staged3dDiff &&
          (staged3dDiff.ghostComponents?.length ?? 0) > 0
        ) {
          const afterDs = new Cesium.CustomDataSource("compare-staged-after");
          stagedAfterDataSource = afterDs;
          void viewer.dataSources.add(afterDs);
          const stagedDoc: EditableModelDocument = {
            ...visualDocument,
            components: [
              ...visualDocument.components,
              ...(staged3dDiff.ghostComponents ?? []),
            ],
          };
          stagedAfterCollection = buildSandboxMapPrimitives(
            Cesium,
            afterDs.entities,
            stagedDoc,
            selectedComponentIdsRef.current,
            ground,
            effectiveClip,
            false,
          ).collection;
          afterStructCollectionRef.current = stagedAfterCollection;
          bindSplitClippingToCollection(
            Cesium,
            stagedAfterCollection,
            afterClippingPlanesRef.current,
            afterClipUniformRef.current,
          );
          viewer.scene.primitives.add(stagedAfterCollection);
        }
        viewer.scene.requestRender();
        const originKey = JSON.stringify([renderedDocument.project_id,renderedDocument.origin,primitiveProposal?.actionId,specialistProposal?.candidate_id]);
        const shouldFitSandboxOrProposal =
          (specialistProposal || primitiveProposal || !analysisOverlayActive.current) &&
          (localSandbox || modelViewRef.current || Boolean(primitiveProposal) || Boolean(specialistProposal)) &&
          Boolean(preview.bounds);
        if (shouldFitSandboxOrProposal && preview.bounds) {
          if (!sandboxWasFitted.current || sandboxLastOrigin.current !== originKey) {
            sandboxCameraReady.current = false;
            const flight = ++sandboxFlightGeneration.current;
            const assistantLeft=document.querySelector('[aria-label="StruvoCivil Assistant"]')?.getBoundingClientRect().left;
            const availableWidth=assistantLeft===undefined?viewer.canvas.clientWidth:Math.max(240,Math.min(viewer.canvas.clientWidth,assistantLeft-viewer.canvas.getBoundingClientRect().left));
            const fovy=Number((viewer.camera.frustum as {fovy?:number}).fovy ?? Math.PI/3);
            const framed=frameEntities(Cesium,ds.entities.values,preview.bounds,.45,Cesium.Math.toRadians(-28),fovy,availableWidth/Math.max(1,viewer.canvas.clientHeight),entity=>!!entity.properties?.getValue(Cesium.JulianDate.now())?.structuralPresentation);
            viewer.camera.flyToBoundingSphere(framed.sphere, { offset: new Cesium.HeadingPitchRange(0.45, Cesium.Math.toRadians(-28), framed.range), duration: primitiveProposal ? 0 : 0.9, complete: () => { if (flight === sandboxFlightGeneration.current) {const shift=framed.range*Math.tan(fovy/2)*(viewer.canvas.clientWidth-availableWidth)/Math.max(1,viewer.canvas.clientHeight);if(Math.abs(shift)>0.001)viewer.camera.moveRight(shift);sandboxWasFitted.current = true;sandboxLastOrigin.current = originKey;sandboxCameraReady.current = true;viewer.scene.requestRender();} }, cancel: () => { if (flight === sandboxFlightGeneration.current) {sandboxWasFitted.current = false;sandboxCameraReady.current = Boolean(primitiveProposal);} } });
            viewer.scene.requestRender();
          } else {
            sandboxCameraReady.current = true;
          }
        } else {
          sandboxCameraReady.current = true;
        }
        let postRenderRetries = 0;
        const scheduleRetryRender = () => {
          if (cancelled || postRenderRetries >= 24) return;
          postRenderRetries += 1;
          window.requestAnimationFrame(() => {
            if (!cancelled && !viewer.isDestroyed?.()) viewer.scene.requestRender();
          });
        };
        removePostRender = viewer.scene.postRender.addEventListener(() => {
          if (cancelled || (preview.bounds && (specialistProposal || !analysisOverlayActive.current) && !sandboxCameraReady.current)) return;
          for (let i = 0; i < preview.collection.length; i++) {
            if (!preview.collection.get(i).ready) {
              scheduleRetryRender();
              return;
            }
          }
          const canvasRect = viewer.canvas.getBoundingClientRect();
          const assistantRect = document.querySelector('[aria-label="StruvoCivil Assistant"]')?.getBoundingClientRect();
          const canvasRightBound =
            assistantRect && assistantRect.left > canvasRect.left && assistantRect.left < canvasRect.right
              ? Math.max(40, assistantRect.left - canvasRect.left)
              : viewer.canvas.clientWidth;
          if(primitiveProposal?.candidate){
            const position=ds.entities.getById(`editable:${primitiveProposal.candidate.id}`)?.position?.getValue(viewer.clock.currentTime);
            const point=position&&Cesium.SceneTransforms.worldToWindowCoordinates(viewer.scene,position);
            if(!point||point.x<0||point.x>canvasRightBound||point.y<0||point.y>viewer.canvas.clientHeight){
              scheduleRetryRender();
              return;
            }
          }
          viewer.scene.canvas.dataset.sandboxReady = "true";
          viewer.scene.canvas.dataset.modelProject=String(editableModel.project_id);
          viewer.scene.canvas.dataset.modelScenario=String(effectiveScenarioId ?? editableModel.scenario_id);
          viewer.scene.canvas.dataset.modelRevision=String(modelRevisionId ?? "");
          if(primitiveProposal){viewer.scene.canvas.dataset.primitivePreview=primitiveProposal.actionId;outcome(primitiveProposal,true,`Temporary ${primitiveProposal.candidate?.category} preview rendered. This receipt records a preview only; current approval status is shown in the editor.`);}
          else delete viewer.scene.canvas.dataset.primitivePreview;
          if(specialistProposal){
            for(const id of specialistProposal.added_component_ids){const position=ds.entities.getById(`editable:${id}`)?.position?.getValue(viewer.clock.currentTime),point=position&&Cesium.SceneTransforms.worldToWindowCoordinates(viewer.scene,position);if(!point||point.x<0||point.x>canvasRightBound||point.y<0||point.y>viewer.canvas.clientHeight){scheduleRetryRender();return;}}
            viewer.scene.canvas.dataset.specialistPreview=specialistProposal.candidate_id;
            window.dispatchEvent(new CustomEvent('geoai:specialist-preview-rendered',{detail:{candidateId:specialistProposal.candidate_id,projectId:specialistProposal.project_id,scenarioId:specialistProposal.scenario_id,revisionId:specialistProposal.source_revision_id,ok:true}}));
          }else delete viewer.scene.canvas.dataset.specialistPreview;
          removePostRender?.(); removePostRender = null;
        });
        viewer.scene.requestRender();
        return;
      }
      const origin = Cesium.Cartesian3.fromDegrees(lng, lat, ground + elevation);
      const enu = Cesium.Transforms.eastNorthUpToFixedFrame(origin);
      const headingRad = Cesium.Math.toRadians(documentHeading || 0);
      const toWorld = (point: [number, number, number]) => {
        const east = point[0] * Math.cos(headingRad) - point[1] * Math.sin(headingRad);
        const north = point[0] * Math.sin(headingRad) + point[1] * Math.cos(headingRad);
        return Cesium.Matrix4.multiplyByPoint(enu, new Cesium.Cartesian3(east, north, point[2]), new Cesium.Cartesian3());
      };
      for (const component of editableModel.components) {
        if (!isComponentDisplayVisible(component, componentVisibilityOverrides, hiddenComponentIds)) continue;
        const selected = selectedComponentIdsRef.current.includes(component.id);
        const color = Cesium.Color.fromCssColorString(component.material.color || "#94A3B8").withAlpha(selected ? 0.96 : 0.84);
        const properties = { editableComponentId: component.id, layer: component.category, objectType: component.geometry.kind, material: component.material.name };
        const position = toWorld(component.transform.position);
        const rotation = component.transform.rotation_deg;
        const orientation = Cesium.Transforms.headingPitchRollQuaternion(
          position,
          new Cesium.HeadingPitchRoll(
            -(headingRad + Cesium.Math.toRadians(rotation[2])),
            -Cesium.Math.toRadians(rotation[1]),
            Cesium.Math.toRadians(rotation[0]),
          ),
        );
        if (component.geometry.kind === "box" || component.geometry.kind === "extrusion") {
          const size = component.geometry.size.map((value, index) => Math.max(0.02, value * component.transform.scale[index]));
          ds.entities.add({
            id: `editable:${component.id}`,
            name: component.name,
            position,
            orientation,
            properties,
            box: {
              shadows: Cesium.ShadowMode.ENABLED,
              dimensions: new Cesium.Cartesian3(size[0], size[1], size[2]),
              material: color,
              // Selection uses the label and transform axes below. Entity outlines
              // can trigger unsupported terrain-outline paths in Cesium.
              outline: false,
            },
          });
        } else if (component.geometry.kind === "cylinder" || component.geometry.kind === "sweep") {
          const frame = cylinderFrame(component);
          if (!Number.isFinite(frame.length) || frame.length < .001) continue;
          const localMid = frame.center.toArray() as [number, number, number];
          const worldStart = toWorld(frame.start.toArray() as [number, number, number]);
          const worldEnd = toWorld(frame.end.toArray() as [number, number, number]);
          const direction = Cesium.Cartesian3.normalize(Cesium.Cartesian3.subtract(worldEnd, worldStart, new Cesium.Cartesian3()), new Cesium.Cartesian3());
          const axis = Cesium.Cartesian3.cross(Cesium.Cartesian3.UNIT_Z, direction, new Cesium.Cartesian3());
          const dot = Math.max(-1, Math.min(1, direction.z));
          const cylinderOrientation = Cesium.Cartesian3.magnitude(axis) > 1e-8
            ? Cesium.Quaternion.fromAxisAngle(Cesium.Cartesian3.normalize(axis, axis), Math.acos(dot))
            : Cesium.Quaternion.fromAxisAngle(Cesium.Cartesian3.UNIT_X, dot < 0 ? Math.PI : 0);
          const length = Math.max(0.02, frame.length);
          const radius = Math.max(0.01, frame.radius);
          ds.entities.add({
            id: `editable:${component.id}`,
            name: component.name,
            position: toWorld(localMid),
            orientation: cylinderOrientation,
            properties,
            cylinder: {
              shadows: Cesium.ShadowMode.ENABLED,
              length,
              topRadius: radius,
              bottomRadius: radius,
              material: color,
              outline: false,
            },
          });
        }
        if (selected) {
          ds.entities.add({
            id: `selected-label:${component.id}`,
            position,
            label: {
              text: component.name.toUpperCase(),
              font: "600 12px sans-serif",
              fillColor: Cesium.Color.fromCssColorString(MAP_COLORS.primary),
              showBackground: true,
              backgroundColor: Cesium.Color.BLACK.withAlpha(0.72),
              pixelOffset: new Cesium.Cartesian2(0, -22),
              verticalOrigin: Cesium.VerticalOrigin.BOTTOM,
              disableDepthTestDistance: Number.POSITIVE_INFINITY,
            },
          });
          const p = component.transform.position;
          const axisLength = 8;
          ([
            ["x", [p[0] + axisLength, p[1], p[2]], Cesium.Color.RED],
            ["y", [p[0], p[1] + axisLength, p[2]], Cesium.Color.LIME],
            ["z", [p[0], p[1], p[2] + axisLength], Cesium.Color.DODGERBLUE],
          ] as const).forEach(([axis, endpoint, axisColor]) => ds.entities.add({
            id: `gizmo:${component.id}:${axis}`,
            polyline: { positions: [position, toWorld(endpoint as [number, number, number])], width: 4, material: axisColor },
          }));
        }
      }
      viewer.scene.requestRender();
    })().catch((failure: unknown) => { if (!cancelled) setCadMeshError(failure instanceof Error ? failure.message : "CAD geometry could not load."); });
    return () => {
      cancelled = true;
      removePickPoints(); removePickInvalidation(); if (!viewer.isDestroyed?.()) { delete viewer.canvas.dataset.componentPickPoints; delete viewer.canvas.dataset.modelProject; delete viewer.canvas.dataset.modelScenario; delete viewer.canvas.dataset.modelRevision; ds.entities.removeAll(); }
      disposeTransform?.();
      beforeStructCollectionRef.current = null;
      afterStructCollectionRef.current = null;
      if(!viewer.isDestroyed?.()){if(ghostCollection)viewer.scene.primitives.remove(ghostCollection);if(ghostDataSource)viewer.dataSources.remove(ghostDataSource,true);if(stagedAfterCollection)viewer.scene.primitives.remove(stagedAfterCollection);if(stagedAfterDataSource)viewer.dataSources.remove(stagedAfterDataSource,true);}
      removePostRender?.();
      pickMetadataRef.current = new Map();
      sandboxPickIndexRef.current = null;
      sandboxCollectionRef.current = null;
      sandboxRenderedDocRef.current = null;
      if (!viewer.isDestroyed?.()) delete viewer.canvas.dataset.largeScene;
      if (localSandbox && !viewer.isDestroyed?.()) delete viewer.scene.canvas.dataset.sandboxReady;
      if (sandboxCollection && !viewer.isDestroyed?.()) viewer.scene.primitives.remove(sandboxCollection);
    };
  // Only scene-relevant editor fields participate; selection and transform settings
  // are applied in a dedicated lightweight effect without rebuilding 56k primitives.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loaded, projectId, scenarioId, effectiveScenarioId, modelRevisionId, editableModel, componentPreview, analysisFocusKey, elasticResults?.hideModel, structuralOpacityKey, terrainEpoch, localSandbox, acceptedPlacement, displayElevation, alignment, effectiveClip, sectionClipLine, namedSectionPlanes, xrayMode, heatmapMode, utilizationHeatmapEnabled, componentUtilizations, activeClashFocus, federatedComponents, simMode, constructionPhaseIndex, foundationAppearance, componentVisibilityOverrides, hiddenComponentIds, scene3dLayers, renderResolution, compareActive, staged3dDiff, editor?.comparison, editor?.platformPreview]);

  useEffect(() => {
    const viewer = viewerRef.current;
    const Cesium = cesiumRef.current;
    const collection = sandboxCollectionRef.current;
    const renderedDocument = sandboxRenderedDocRef.current;
    const ds = dataSourcesRef.current.get("editable-model");
    if (!loaded || !viewer || !Cesium || viewer.isDestroyed?.() || !collection) return;

    const restoredAttributes: Array<{
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      primitive: any;
      id: unknown;
      color: Uint8Array;
    }> = [];
    if (selectedComponentIds.length > 0 && selectedComponentIds.length <= 64) {
      for (const selId of selectedComponentIds) {
        const payload = pickMetadataRef.current.get(selId);
        if (!payload) continue;
        for (let i = 0; i < collection.length; i += 1) {
          const prim = collection.get(i);
          if (!prim || prim.isDestroyed?.() || (prim as { _struvoMergedChunk?: boolean })._struvoMergedChunk || !prim.getGeometryInstanceAttributes) continue;
          try {
            const attrs = prim.getGeometryInstanceAttributes(payload);
            if (!attrs?.color) continue;
            const prevColor = new Uint8Array(attrs.color);
            const tint = Cesium.Color.fromBytes(prevColor[0], prevColor[1], prevColor[2], prevColor[3]);
            const highlight = Cesium.Color.fromCssColorString("#74b7dc").withAlpha(tint.alpha);
            attrs.color = Cesium.ColorGeometryInstanceAttribute.toValue(
              Cesium.Color.lerp(tint, highlight, 0.35, new Cesium.Color()),
            );
            restoredAttributes.push({ primitive: prim, id: payload, color: prevColor });
            break;
          } catch {
            // instance not in this primitive
          }
        }
      }
      if (restoredAttributes.length > 0) viewer.scene.requestRender();
    }

    let disposeTransform: (() => void) | undefined;
    if (
      renderedDocument &&
      editor &&
      !editor.comparison &&
      !editor.platformPreview &&
      !componentPreview &&
      editor.tool !== "select" &&
      selectedComponentIds.length > 0
    ) {
      const storeSnap = useProjectStore.getState();
      disposeTransform = installCesiumTransform(
        Cesium,
        viewer,
        renderedDocument,
        selectedComponentIds,
        {
          mode: editor.tool,
          coordinates: editor.coordinateMode,
          pivot: editor.pivotMode,
          translationSnap: editor.snapMeters,
          rotationSnap: editor.rotationSnap,
          scaleSnap: editor.scaleSnap,
        },
        collection,
        editor.commitTransforms,
        setTransformReadout,
        alignment,
        ds?.entities?.values ?? [],
        setTransformPointer,
        {
          projectId: projectId ?? renderedDocument.project_id,
          editScope: storeSnap.editScope,
          lockedExceptionIds: storeSnap.lockedExceptionIds,
          draftId: storeSnap.activeDraft?.draftId ?? null,
          baseRevisionId: modelRevisionId ?? null,
          studioId: storeSnap.activeStudio,
        },
      );
    }

    return () => {
      disposeTransform?.();
      if (!viewer.isDestroyed?.()) {
        for (const item of restoredAttributes) {
          if (!item.primitive.isDestroyed?.()) {
            try {
              item.primitive.getGeometryInstanceAttributes(item.id).color = item.color;
            } catch {
              // disposed with model rebuild
            }
          }
        }
        if (restoredAttributes.length > 0) viewer.scene.requestRender();
      }
    };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loaded, sandboxBuildEpoch, selectedComponentIds, alignment, projectId, modelRevisionId, componentPreview, editor?.tool, editor?.coordinateMode, editor?.pivotMode, editor?.snapMeters, editor?.rotationSnap, editor?.scaleSnap, editor?.commitTransforms, editor?.comparison, editor?.platformPreview]);

  // Dual CesiumJS Split-Wipe: synchronize imagery/tilesets (SplitDirection + scene.splitPosition)
  // AND 3D structural primitive/model collections bound to synchronized ClippingPlaneCollections
  useEffect(() => {
    const viewer = viewerRef.current;
    const Cesium = cesiumRef.current;
    if (!loaded || !viewer || !Cesium || viewer.isDestroyed?.()) return;

    const isSplitWipe = compareActive && compareMode === "split_wipe";
    const clampedRatio = Number.isFinite(compareSplitRatio)
      ? Math.min(1, Math.max(0, compareSplitRatio))
      : 0.5;

    viewer.scene.splitPosition = isSplitWipe ? clampedRatio : 0.5;

    const imageryCount = viewer.imageryLayers?.length ?? 0;
    for (let i = 0; i < imageryCount; i += 1) {
      const layer = viewer.imageryLayers.get(i);
      if (!layer) continue;
      if (!isSplitWipe) {
        layer.splitDirection = Cesium.SplitDirection.NONE;
      } else if (i === 0) {
        layer.splitDirection =
          imageryCount > 1 ? Cesium.SplitDirection.LEFT : Cesium.SplitDirection.NONE;
      } else {
        layer.splitDirection = Cesium.SplitDirection.RIGHT;
      }
    }

    if (context3dTilesetRef.current) {
      context3dTilesetRef.current.splitDirection = isSplitWipe
        ? Cesium.SplitDirection.RIGHT
        : Cesium.SplitDirection.NONE;
    }
    for (const tile of [
      photorealisticTilesRef.current?.google,
      photorealisticTilesRef.current?.ion,
    ] as Array<{ splitDirection?: unknown } | null | undefined>) {
      if (tile) {
        tile.splitDirection = isSplitWipe
          ? Cesium.SplitDirection.RIGHT
          : Cesium.SplitDirection.NONE;
      }
    }

    const beforeColl = beforeStructCollectionRef.current;
    const afterColl = afterStructCollectionRef.current;
    if (beforeColl) {
      beforeColl.show = !compareActive || compareMode !== "after";
    }
    if (afterColl) {
      afterColl.show = !compareActive || compareMode !== "before";
    }

    const syncSplitClipping = () => {
      if (viewer.isDestroyed?.()) return;
      const anchorLng = acceptedPlacement?.longitude ?? previewLng;
      const anchorLat = acceptedPlacement?.latitude ?? previewLat;
      const enuMatrix = Cesium.Transforms.eastNorthUpToFixedFrame(
        Cesium.Cartesian3.fromDegrees(anchorLng, anchorLat, displayElevation),
      );
      const activeSectionPlanes = computeCesiumSectionPlanes(
        Cesium,
        effectiveClip,
        sectionClipLine,
        namedSectionPlanes,
        editableBounds.center,
      );

      if (activeSectionPlanes.length > 0) {
        if (!sectionClippingPlanesRef.current) {
          sectionClippingPlanesRef.current = new Cesium.ClippingPlaneCollection({
            modelMatrix: enuMatrix,
            planes: activeSectionPlanes,
            enabled: true,
            unionClippingRegions: false,
            edgeWidth: 1.2,
            edgeColor: Cesium.Color.fromCssColorString("#22d3ee"),
          });
        } else {
          sectionClippingPlanesRef.current.enabled = true;
          sectionClippingPlanesRef.current.unionClippingRegions = false;
          sectionClippingPlanesRef.current.modelMatrix = enuMatrix;
          sectionClippingPlanesRef.current.removeAll();
          for (const pl of activeSectionPlanes) {
            sectionClippingPlanesRef.current.add(pl);
          }
        }
      } else if (sectionClippingPlanesRef.current) {
        sectionClippingPlanesRef.current.enabled = false;
        sectionClippingPlanesRef.current.removeAll();
      }

      if (!isSplitWipe) {
        beforeClipUniformRef.current.active = 0;
        afterClipUniformRef.current.active = 0;
        if (beforeClippingPlanesRef.current) {
          beforeClippingPlanesRef.current.enabled = false;
        }
        if (afterClippingPlanesRef.current) {
          afterClippingPlanesRef.current.enabled = false;
        }
        const activeSectionColl =
          activeSectionPlanes.length > 0 ? sectionClippingPlanesRef.current : undefined;
        if (beforeStructCollectionRef.current) {
          beforeStructCollectionRef.current.clippingPlanes = activeSectionColl;
        }
        if (afterStructCollectionRef.current) {
          afterStructCollectionRef.current.clippingPlanes = activeSectionColl;
        }
        syncCollectionSplitUniforms(beforeStructCollectionRef.current, beforeClipUniformRef.current);
        syncCollectionSplitUniforms(afterStructCollectionRef.current, afterClipUniformRef.current);
        if (modelsRef.current.main && !modelsRef.current.main.isDestroyed?.()) {
          modelsRef.current.main.clippingPlanes = activeSectionColl;
        }
        if (modelsRef.current.excav && !modelsRef.current.excav.isDestroyed?.()) {
          modelsRef.current.excav.clippingPlanes = activeSectionColl;
        }
        if (
          realityCapturePrimitiveRef.current?.primitive &&
          "clippingPlanes" in realityCapturePrimitiveRef.current.primitive
        ) {
          realityCapturePrimitiveRef.current.primitive.clippingPlanes = activeSectionColl;
        }
        viewer.scene.requestRender();
        return;
      }

      const computed = computeCesiumSplitPlanes(
        Cesium,
        viewer.scene,
        clampedRatio,
        anchorLng,
        anchorLat,
        displayElevation,
      );

      const beforePlanes = [computed.leftClippingPlane, ...activeSectionPlanes];
      if (!beforeClippingPlanesRef.current) {
        beforeClippingPlanesRef.current = new Cesium.ClippingPlaneCollection({
          modelMatrix: computed.enuMatrix,
          planes: beforePlanes,
          enabled: true,
          unionClippingRegions: false,
          edgeWidth: 1.5,
          edgeColor: Cesium.Color.fromCssColorString("#38bdf8"),
        });
      } else {
        beforeClippingPlanesRef.current.enabled = true;
        beforeClippingPlanesRef.current.unionClippingRegions = false;
        beforeClippingPlanesRef.current.modelMatrix = computed.enuMatrix;
        beforeClippingPlanesRef.current.removeAll();
        for (const pl of beforePlanes) {
          beforeClippingPlanesRef.current.add(pl);
        }
      }

      const afterPlanes = [computed.rightClippingPlane, ...activeSectionPlanes];
      if (!afterClippingPlanesRef.current) {
        afterClippingPlanesRef.current = new Cesium.ClippingPlaneCollection({
          modelMatrix: computed.enuMatrix,
          planes: afterPlanes,
          enabled: true,
          unionClippingRegions: false,
          edgeWidth: 1.5,
          edgeColor: Cesium.Color.fromCssColorString("#38bdf8"),
        });
      } else {
        afterClippingPlanesRef.current.enabled = true;
        afterClippingPlanesRef.current.unionClippingRegions = false;
        afterClippingPlanesRef.current.modelMatrix = computed.enuMatrix;
        afterClippingPlanesRef.current.removeAll();
        for (const pl of afterPlanes) {
          afterClippingPlanesRef.current.add(pl);
        }
      }

      beforeClipUniformRef.current.plane = computed.leftPlaneEC;
      beforeClipUniformRef.current.active = 1;
      afterClipUniformRef.current.plane = computed.rightPlaneEC;
      afterClipUniformRef.current.active = 1;

      bindSplitClippingToCollection(
        Cesium,
        beforeStructCollectionRef.current,
        beforeClippingPlanesRef.current,
        beforeClipUniformRef.current,
      );
      bindSplitClippingToCollection(
        Cesium,
        afterStructCollectionRef.current,
        afterClippingPlanesRef.current,
        afterClipUniformRef.current,
      );
      syncCollectionSplitUniforms(beforeStructCollectionRef.current, beforeClipUniformRef.current);
      syncCollectionSplitUniforms(afterStructCollectionRef.current, afterClipUniformRef.current);

      if (modelsRef.current.main && !modelsRef.current.main.isDestroyed?.()) {
        modelsRef.current.main.clippingPlanes = beforeClippingPlanesRef.current;
      }
      if (modelsRef.current.excav && !modelsRef.current.excav.isDestroyed?.()) {
        modelsRef.current.excav.clippingPlanes = afterClippingPlanesRef.current;
      }
      if (
        realityCapturePrimitiveRef.current?.primitive &&
        "clippingPlanes" in realityCapturePrimitiveRef.current.primitive
      ) {
        realityCapturePrimitiveRef.current.primitive.clippingPlanes =
          afterClippingPlanesRef.current;
      }

      viewer.scene.requestRender();
    };

    syncSplitClipping();
    if (!isSplitWipe) return;

    const prevPctChanged = viewer.camera.percentageChanged;
    viewer.camera.percentageChanged = 0.005;
    const removeCameraListener = viewer.camera.changed.addEventListener(syncSplitClipping);
    return () => {
      removeCameraListener?.();
      if (!viewer.isDestroyed?.()) {
        viewer.camera.percentageChanged = prevPctChanged;
      }
    };
  }, [
    loaded,
    compareActive,
    compareMode,
    compareSplitRatio,
    acceptedPlacement?.longitude,
    acceptedPlacement?.latitude,
    previewLng,
    previewLat,
    displayElevation,
    effectiveClip,
    sectionClipLine,
    namedSectionPlanes,
    editableBounds.center,
  ]);

  // Render Assistant Unified Draft ENU Ghost Overlay in dedicated CustomDataSource("draft-preview-ghost")
  // without ever overwriting drawnBoundary, drawnAlignment, or pendingGeometry.
  useEffect(() => {
    const viewer = viewerRef.current;
    const Cesium = cesiumRef.current;
    if (!loaded || !viewer || !Cesium || viewer.isDestroyed?.()) return;

    const existing = viewer.dataSources.getByName("draft-preview-ghost")?.[0];
    if (existing) {
      viewer.dataSources.remove(existing, true);
    }

    if (!isDraftPreviewActive || !staged3dDiff) {
      viewer.scene.requestRender();
      return;
    }

    const boxes = staged3dDiff.ghostBoxes ?? [];
    const components = staged3dDiff.ghostComponents ?? [];
    if (boxes.length === 0 && components.length === 0) {
      viewer.scene.requestRender();
      return;
    }

    const ghostDs = new Cesium.CustomDataSource("draft-preview-ghost");
    void viewer.dataSources.add(ghostDs);

    const originLng =
      acceptedPlacement?.longitude ??
      (editableModel && (editableModel.origin.lng !== 0 || editableModel.origin.lat !== 0)
        ? editableModel.origin.lng
        : centerLng);
    const originLat =
      acceptedPlacement?.latitude ??
      (editableModel && (editableModel.origin.lng !== 0 || editableModel.origin.lat !== 0)
        ? editableModel.origin.lat
        : centerLat);
    const originElev = displayElevation;
    const headingRad = Cesium.Math.toRadians(
      acceptedPlacement?.heading ?? editableModel?.origin.heading_deg ?? 0,
    );
    const originCart = Cesium.Cartesian3.fromDegrees(originLng, originLat, originElev);
    const enu = Cesium.Transforms.eastNorthUpToFixedFrame(originCart);

    const toEnuWorld = (pt: [number, number, number]) => {
      const east = pt[0] * Math.cos(headingRad) - pt[1] * Math.sin(headingRad);
      const north = pt[0] * Math.sin(headingRad) + pt[1] * Math.cos(headingRad);
      return Cesium.Matrix4.multiplyByPoint(
        enu,
        new Cesium.Cartesian3(east, north, pt[2]),
        new Cesium.Cartesian3(),
      );
    };

    boxes.forEach((box, idx) => {
      const pos = toEnuWorld(box.center_m);
      const color = Cesium.Color.fromCssColorString(box.color || "#14b8a6").withAlpha(0.36);
      ghostDs.entities.add({
        id: `draft-ghost-box:${box.id ?? idx}`,
        name: box.label,
        position: pos,
        box: {
          dimensions: new Cesium.Cartesian3(
            Math.max(0.1, box.size_m[0]),
            Math.max(0.1, box.size_m[1]),
            Math.max(0.1, box.size_m[2]),
          ),
          material: color,
          outline: true,
          outlineColor: Cesium.Color.fromCssColorString(box.color || "#0f766e"),
        },
      });
    });

    components.forEach((comp) => {
      const pos = toEnuWorld(comp.transform.position);
      const rot = comp.transform.rotation_deg;
      const orientation = Cesium.Transforms.headingPitchRollQuaternion(
        pos,
        new Cesium.HeadingPitchRoll(
          -(headingRad + Cesium.Math.toRadians(rot[2])),
          -Cesium.Math.toRadians(rot[1]),
          Cesium.Math.toRadians(rot[0]),
        ),
      );
      const size =
        comp.geometry.kind === "box" || comp.geometry.kind === "extrusion"
          ? comp.geometry.size.map((v, i) => Math.max(0.1, v * comp.transform.scale[i]))
          : [1, 1, 1];
      ghostDs.entities.add({
        id: `draft-ghost-comp:${comp.id}`,
        name: comp.name,
        position: pos,
        orientation,
        box: {
          dimensions: new Cesium.Cartesian3(size[0], size[1], size[2]),
          material: Cesium.Color.fromCssColorString("#14b8a6").withAlpha(0.32),
          outline: true,
          outlineColor: Cesium.Color.fromCssColorString("#0f766e"),
        },
      });
    });

    viewer.scene.requestRender();

    return () => {
      if (!viewer.isDestroyed?.()) {
        viewer.dataSources.remove(ghostDs, true);
        viewer.scene.requestRender();
      }
    };
  }, [
    loaded,
    isDraftPreviewActive,
    staged3dDiff,
    acceptedPlacement,
    editableModel,
    centerLng,
    centerLat,
    displayElevation,
  ]);

  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  function getDs(viewer: any, Cesium: any, key: string) {
    const map = dataSourcesRef.current;
    if (map.has(key)) return map.get(key)!;
    const ds = new Cesium.CustomDataSource(key);
    if (["roads", "buildings", "water", "pipeline", "construction", "project", "labels"].includes(key)) ds.show = !modelViewRef.current;
    viewer.dataSources.add(ds);
    map.set(key, ds);
    return ds;
  }

  const clearDs = (key: string) => {
    dataSourcesRef.current.get(key)?.entities.removeAll();
  };

  /** Photorealistic Ion/Google 3D tiles — gated by the "3D city tiles" layer. */
  const photorealisticTilesOn = globalBuildingsVisible(layers.tiles3d, terrainReady, disableVendor3DTiles);
  const context3dTilesOn = globalBuildingsVisible(context3dMode !== "off", terrainReady, disableVendor3DTiles);

  // Init viewer
  useEffect(() => {
    const dataSources = dataSourcesRef.current;
    let cancelled = false;
    let onCaptureViewportRef: ((event: Event) => void) | null = null;
    (async () => {
      try {
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        (window as any).CESIUM_BASE_URL = "/cesium";
        const Cesium = await loadCesiumRuntime();
        if (cancelled || !containerRef.current || viewerRef.current) return;
        cesiumRef.current = Cesium;

        const runtime = await fetchMapRuntimeConfig().catch(() => ({ cesium_ion_token: null, google_maps_api_key: null }));
        mapRuntimeRef.current = runtime;
        if (!runtime.cesium_ion_token) setTerrainStatus("WORLD TERRAIN · TOKEN REQUIRED");

        const token = runtime.cesium_ion_token ?? undefined;
        if (token) Cesium.Ion.defaultAccessToken = token;
        if (cancelled || !containerRef.current || viewerRef.current) return;

        const viewer = new Cesium.Viewer(containerRef.current, {
          baseLayer: false,
          baseLayerPicker: false,
          geocoder: false,
          timeline: false,
          animation: false,
          sceneModePicker: false,
          homeButton: false,
          navigationHelpButton: false,
          infoBox: false,
          selectionIndicator: false,
          fullscreenButton: false,
          terrain: createFlatTerrain(Cesium),
          contextOptions: { webgl: { powerPreference: "high-performance" } },
        });
        viewer.scene.requestRenderMode = graphicsEditor;
        viewer.scene.maximumRenderTimeChange = Infinity;
        viewer.scene.globe.depthTestAgainstTerrain = true;
        viewer.scene.globe.showGroundAtmosphere = true;
        viewer.scene.globe.atmosphereBrightnessShift = 0.08;
        viewer.scene.globe.atmosphereSaturationShift = 0.15;
        if (viewer.scene.skyAtmosphere) viewer.scene.skyAtmosphere.atmosphereLightIntensity = 12.0;
        viewer.scene.fog.enabled = true;
        viewer.scene.fog.density = 0.00015;
        viewer.scene.screenSpaceCameraController.maximumZoomDistance = 19_500_000;
        viewer.scene.globe.baseColor = Cesium.Color.fromCssColorString("#1e293b");
        let lastTileRenderMs = 0;
        viewer.scene.globe.tileLoadProgressEvent.addEventListener(() => {
          if (viewer.isDestroyed()) return;
          if (viewer.canvas.dataset.largeScene === "true") {
            const nowMs = performance.now();
            if (nowMs - lastTileRenderMs < 150) return;
            lastTileRenderMs = nowMs;
          }
          viewer.scene.requestRender();
        });
        // Selection is owned by the workspace; Cesium's default click selection
        // otherwise competes with drawing and noneditable-context filtering.
        viewer.screenSpaceEventHandler.removeInputAction(Cesium.ScreenSpaceEventType.LEFT_CLICK);
        viewer.screenSpaceEventHandler.removeInputAction(Cesium.ScreenSpaceEventType.LEFT_DOUBLE_CLICK);
        viewerRef.current = viewer;
        const onCaptureViewport = (event: Event) => {
          const cb = (event as CustomEvent<{ onCapture?: (dataUrl: string) => void }>).detail?.onCapture;
          if (!cb || viewer.isDestroyed()) return;
          try {
            viewer.render();
            const src = viewer.canvas;
            if (!src || src.width <= 0 || src.height <= 0) return;
            const probe = document.createElement("canvas");
            probe.width = 96;
            probe.height = Math.max(48, Math.round((src.height / Math.max(1, src.width)) * 96));
            const probeCtx = probe.getContext("2d");
            if (probeCtx) {
              probeCtx.drawImage(src, 0, 0, probe.width, probe.height);
              if (isCanvasBlankOrUniformlyDark(probeCtx, probe.width, probe.height)) {
                return;
              }
            }
            const out = document.createElement("canvas");
            out.width = 640;
            out.height = Math.max(240, Math.round((src.height / Math.max(1, src.width)) * 640));
            const ctx = out.getContext("2d");
            if (ctx) {
              fillCanvasWhite(ctx, out.width, out.height);
              ctx.drawImage(src, 0, 0, out.width, out.height);
              if (!isCanvasBlankOrUniformlyDark(ctx, out.width, out.height)) {
                cb(out.toDataURL("image/jpeg", 0.72));
              }
            }
          } catch { /* Ignore WebGL capture failures */ }
        };
        onCaptureViewportRef = onCaptureViewport;
        window.addEventListener("geoai:capture-viewport", onCaptureViewport);
        if (graphicsEditor) graphicsRef.current = bindWorkspaceGraphics(viewer, () => qualityRef.current, setGraphicsContext, () => { setLoaded(false); setRuntimeRetry(value => value + 1); }, () => hardwareRef.current);
        setLoaded(true);
      } catch (e) {
        setError(`Cesium failed to load: ${e instanceof Error ? e.message : e}`);
      }
    })();
    return () => {
      cancelled = true;
      if (onCaptureViewportRef) {
        window.removeEventListener("geoai:capture-viewport", onCaptureViewportRef);
        onCaptureViewportRef = null;
      }
      destroyInputHandler(handlerRef.current);
      handlerRef.current = null;
      const viewer = viewerRef.current;
      if (viewer) {
        photorealisticTilesRef.current = destroyPhotorealisticTiles(
          viewer,
          photorealisticTilesRef.current,
          "viewer destroyed",
        );
      }
      graphicsRef.current?.dispose(); graphicsRef.current = null;
      dataSources.clear();
      viewerRef.current?.destroy?.();
      viewerRef.current = null;
    };
  }, [localSandbox, runtimeRetry, graphicsEditor]);

  // Keep provider credits visible in the Engineering dock instead of over the scene.
  useEffect(() => {
    const viewer = viewerRef.current;
    if (!loaded || !creditsContainer || !viewer || viewer.isDestroyed()) return;
    const credits = viewer.bottomContainer as HTMLElement;
    const originalParent = credits.parentNode;
    creditsContainer.appendChild(credits);
    return () => {
      if (viewer.isDestroyed()) credits.remove();
      else originalParent?.appendChild(credits);
    };
  }, [loaded, creditsContainer]);

  // Swap basemap imagery in 3D
  useEffect(() => {
    const viewer = viewerRef.current;
    const Cesium = cesiumRef.current;
    if (!viewer || !Cesium || !loaded) return;

    let cancelled = false;
    void (async () => {
      try {
        const token = mapRuntimeRef.current.cesium_ion_token;
        const provider = await loadCesiumBasemapProvider(Cesium, basemap, token);
        if (cancelled || viewer.isDestroyed?.()) return;
        // Resolve the replacement before removing the currently visible basemap.
        viewer.imageryLayers.removeAll();
        satelliteOverlayLayerRef.current = null;
        terrainReliefLayerRef.current = null;
        surveyDemLayerRef.current = null;
        vectorTileLayerRef.current = null;
        viewer.imageryLayers.addImageryProvider(provider);
        setSandboxHasImagery(true);
        setImageryError(null);
        resetImageryAlpha(viewer);
        cesiumDevLog("basemap", `Basemap switched to ${basemap}`);
        viewer.scene.requestRender();
      } catch {
        if (!cancelled && !viewer.isDestroyed?.()) setImageryError("Map imagery could not load. Check the map connection and reload.");
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [basemap, loaded]);

  // Terrain is independent from buildings: hiding OSM buildings must never
  // flatten the project site or invalidate terrain-ground measurements.
  useEffect(() => {
    const viewer = viewerRef.current;
    const Cesium = cesiumRef.current;
    if (!viewer || !Cesium || !loaded) return;

    let cancelled = false;
    void (async () => {
      setTerrainStatus(layers.terrain ? "WORLD TERRAIN · CHECKING" : "TERRAIN · OFF");
      const token = mapRuntimeRef.current.cesium_ion_token;
      if (!layers.terrain || !token) {
        viewer.terrainProvider = new Cesium.EllipsoidTerrainProvider();
        setTerrainStatus(layers.terrain ? "WORLD TERRAIN · TOKEN REQUIRED" : "TERRAIN · OFF");
        setTerrainDetail(layers.terrain ? "Connect world terrain in provider settings to load real elevation automatically." : "Flat reference globe. Real elevations are not loaded.");
        setTerrainEpoch((n) => n + 1);
        viewer.scene.requestRender();
        return;
      }
      try {
        const result = await resolveAutomaticTerrain({
          project: projectTerrain,
          longitude: previewLng,
          latitude: previewLat,
          load: (assetId) => {
            if (token && Cesium.Ion) Cesium.Ion.defaultAccessToken = token;
            if (assetId === 1 && typeof Cesium.createWorldTerrainAsync === "function") {
              return Cesium.createWorldTerrainAsync({
                requestVertexNormals: true,
                requestWaterMask: true,
              });
            }
            return Cesium.CesiumTerrainProvider.fromIonAssetId(assetId, {
              accessToken: token,
              requestVertexNormals: true,
              requestWaterMask: true,
            });
          },
        });
        if (cancelled || viewer.isDestroyed()) return;
        viewer.terrainProvider = result.provider;
        setTerrainStatus(result.source === "project" ? `PROJECT TERRAIN v${result.version} · Check survey evidence` : "WORLD TERRAIN · VISUAL REFERENCE");
        setTerrainDetail(result.source === "project"
          ? "Active project terrain covering this location. Check its survey evidence before using elevations for earthwork."
          : `${result.fallback ?? "Cesium World Terrain selected automatically."} Local resolution and vertical accuracy are not verified. Earthwork quantities require validated ground data.`);
        setTerrainEpoch((n) => n + 1);
        viewer.scene.requestRender();
      } catch {
        if (cancelled || viewer.isDestroyed()) return;
        viewer.terrainProvider = new Cesium.EllipsoidTerrainProvider();
        setTerrainStatus("WORLD TERRAIN · ACCESS FAILED");
        setTerrainDetail("Elevation data could not load. The flat reference globe is not a measured ground surface. Retry or check the world-data connection.");
        setTerrainEpoch((n) => n + 1);
        viewer.scene.requestRender();
      }
    })();
    return () => { cancelled = true; };
  }, [loaded, projectTerrain, layers.terrain, previewLng, previewLat, terrainRetry]);

  useEffect(() => {
    const viewer = viewerRef.current;
    if (!loaded || !viewer || viewer.isDestroyed()) return;
    viewer.scene.verticalExaggeration = Number.isFinite(terrainExaggeration) ? Math.min(3, Math.max(1, terrainExaggeration)) : 1;
    viewer.scene.verticalExaggerationRelativeHeight = 0;
    viewer.scene.requestRender();
  }, [loaded, terrainExaggeration]);

  // Transparent / underground & subsurface ground opacity — globe translucency only (not pipeline/drainage).
  useEffect(() => {
    const viewer = viewerRef.current;
    const Cesium = cesiumRef.current;
    if (!viewer || !Cesium || !loaded || viewer.isDestroyed()) return;

    const subsurfaceActive = groundOpacity < 1;
    const transparentOn = undergroundView || subsurfaceActive;
    viewer.scene.globe.depthTestAgainstTerrain = !transparentOn;
    viewer.scene.screenSpaceCameraController.enableCollisionDetection = !transparentOn && !modelViewRef.current;
    cesiumDevLog(
      "transparent",
      subsurfaceActive
        ? `Subsurface ground opacity ${Math.round(groundOpacity * 100)}%`
        : transparentOn
          ? "Transparent ON (globe translucency)"
          : "Transparent OFF (opaque globe)",
    );

    if (subsurfaceActive) {
      viewer.scene.globe.translucency.enabled = true;
      // The slider is an opacity value, so it must stay the same at every zoom.
      viewer.scene.globe.translucency.frontFaceAlphaByDistance = undefined;
      viewer.scene.globe.translucency.frontFaceAlpha = groundOpacity;
      viewer.scene.globe.translucency.backFaceAlpha = 0.0;
      viewer.scene.globe.undergroundColor = Cesium.Color.fromCssColorString("#0f172a");
    } else if (undergroundView) {
      applyGlobeTranslucency(viewer, Cesium);
      // Unknown-elevation models can be below terrain: its back face must not
      // become an opaque ceiling when framing the saved reference plane.
      viewer.scene.globe.translucency.backFaceAlpha = 0;
    } else {
      resetGlobeTranslucency(viewer);
    }
    viewer.scene.requestRender();
  }, [loaded, undergroundView, groundOpacity]);

  // 3D Context Switcher: Off / Cesium OSM Buildings / Google Photorealistic 3D Tiles.
  useEffect(() => {
    const viewer = viewerRef.current;
    const Cesium = cesiumRef.current;
    if (!viewer || !Cesium || !loaded) return;

    let cancelled = false;
    const prev = context3dTilesetRef.current;
    if (prev && !viewer.isDestroyed?.()) {
      viewer.scene.primitives.remove(prev);
      context3dTilesetRef.current = null;
    }

    const emitRenderedBasemap = (
      provider: "osm" | "mapbox" | "google",
      verifiedGoogleBasemap: boolean,
      reason?: string,
    ) => {
      window.dispatchEvent(
        new CustomEvent("geoai:rendered-basemap", {
          detail: { provider, verifiedGoogleBasemap, reason },
        }),
      );
    };

    const emitStatus = (level: "info" | "warning" | "error", message: string) => {
      window.dispatchEvent(
        new CustomEvent("geoai:gis-layer-status", {
          detail: { source: "context3d", level, message },
        }),
      );
    };

    if (!context3dTilesOn) {
      if (!viewer.isDestroyed?.() && viewer.scene?.globe) {
        viewer.scene.globe.show = true;
      }
      emitRenderedBasemap("osm", false, "context3d_off");
      viewer.scene.requestRender();
      return;
    }

    void (async () => {
      try {
        if (context3dMode === "osm") {
          if (!viewer.isDestroyed?.() && viewer.scene?.globe) {
            viewer.scene.globe.show = true;
          }
          emitRenderedBasemap("osm", false, "osm_3d_buildings");
          const tileset = await Cesium.createOsmBuildingsAsync();
          if (cancelled || viewer.isDestroyed?.()) {
            tileset?.destroy?.();
            return;
          }
          tileset.show = !modelViewRef.current && !viewer.scene.globe.translucency.enabled;
          viewer.scene.primitives.add(tileset);
          context3dTilesetRef.current = tileset;
          window.dispatchEvent(new CustomEvent("geoai:gis-layer-status", { detail: null }));
          viewer.scene.requestRender();
          return;
        }

        if (context3dMode === "google") {
          emitRenderedBasemap("osm", false, "google_tiles_loading");
          const key =
            process.env.NEXT_PUBLIC_GOOGLE_MAPS_API_KEY?.trim() ||
            mapRuntimeRef.current.google_maps_api_key?.trim() ||
            "";
          if (!key) {
            if (!viewer.isDestroyed?.() && viewer.scene?.globe) {
              viewer.scene.globe.show = true;
            }
            emitRenderedBasemap("osm", false, "google_tiles_key_missing");
            emitStatus(
              "warning",
              "Add Google Maps 3D Tiles API key in .env (NEXT_PUBLIC_GOOGLE_MAPS_API_KEY).",
            );
            return;
          }
          const tileset = await Cesium.Cesium3DTileset.fromUrl(
            `https://tile.googleapis.com/v1/3dtiles/root.json?key=${encodeURIComponent(key)}`,
            { showCreditsOnScreen: true },
          );
          if (cancelled || viewer.isDestroyed?.()) {
            tileset?.destroy?.();
            return;
          }
          const canRenderSoleGoogleBasemap =
            !modelViewRef.current &&
            !viewer.scene.globe.translucency.enabled &&
            !tileset.isDestroyed?.();
          tileset.show = canRenderSoleGoogleBasemap;
          viewer.scene.primitives.add(tileset);
          context3dTilesetRef.current = tileset;
          // Hide underlying non-Google globe only when Google Photorealistic 3D Tiles is actively rendered.
          if (viewer.scene?.globe) {
            viewer.scene.globe.show = !canRenderSoleGoogleBasemap;
          }
          emitRenderedBasemap(
            canRenderSoleGoogleBasemap ? "google" : "osm",
            canRenderSoleGoogleBasemap,
            canRenderSoleGoogleBasemap ? "google_tiles_ready" : "google_tiles_obscured_or_model_view",
          );
          window.dispatchEvent(new CustomEvent("geoai:gis-layer-status", { detail: null }));
          viewer.scene.requestRender();
        }
      } catch (err) {
        if (!cancelled) {
          if (!viewer.isDestroyed?.() && viewer.scene?.globe) {
            viewer.scene.globe.show = true;
          }
          emitRenderedBasemap("osm", false, "google_tiles_failed");
          emitStatus(
            "warning",
            err instanceof Error
              ? `3D context provider failed to load: ${err.message}`
              : "3D context provider failed to load.",
          );
        }
      }
    })();

    return () => {
      cancelled = true;
      const active = context3dTilesetRef.current;
      if (active && !viewer.isDestroyed?.()) {
        viewer.scene.primitives.remove(active);
        context3dTilesetRef.current = null;
      }
      if (!viewer.isDestroyed?.() && viewer.scene?.globe) {
        viewer.scene.globe.show = true;
      }
      emitRenderedBasemap("osm", false, "context3d_cleanup");
    };
  }, [loaded, context3dMode, context3dTilesOn, modelView]);

  // Live Satellite & Earth Observation Imagery Feeds (overlay above base imagery).
  useEffect(() => {
    const viewer = viewerRef.current;
    const Cesium = cesiumRef.current;
    if (!viewer || !Cesium || !loaded) return;

    const prev = satelliteOverlayLayerRef.current;
    if (prev && !viewer.isDestroyed?.()) {
      viewer.imageryLayers.remove(prev, true);
      satelliteOverlayLayerRef.current = null;
    }

    if (satelliteLayer === "none") {
      viewer.scene.requestRender();
      return;
    }

    let provider: unknown = null;
    let label = "";
    try {
      if (satelliteLayer === "sentinel2") {
        label = "Copernicus Sentinel-2";
        provider = new Cesium.WebMapServiceImageryProvider({
          url: "https://tiles.maps.eox.at/wms",
          layers: "s2cloudless-2021_3857",
          tilingScheme: new Cesium.WebMercatorTilingScheme(),
          parameters: { format: "image/jpeg", transparent: false },
        });
      } else if (satelliteLayer === "worldcover") {
        label = "ESA WorldCover 10m";
        provider = new Cesium.WebMapServiceImageryProvider({
          url: "https://services.terrascope.be/wms/v2",
          layers: "WORLDCOVER_2021_MAP",
          parameters: { format: "image/png", transparent: true },
        });
      } else if (satelliteLayer === "nasa_gibs") {
        label = "NASA GIBS True Color";
        provider = new Cesium.WebMapTileServiceImageryProvider({
          url: "https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/VIIRS_SNPP_CorrectedReflectance_TrueColor/default/2024-11-01/GoogleMapsCompatible_Level9/{TileMatrix}/{TileRow}/{TileCol}.jpg",
          layer: "VIIRS_SNPP_CorrectedReflectance_TrueColor",
          style: "default",
          format: "image/jpeg",
          tileMatrixSetID: "GoogleMapsCompatible_Level9",
          maximumLevel: 9,
        });
      } else if (satelliteLayer === "bhuvan") {
        label = "ISRO Bhuvan LULC";
        provider = new Cesium.WebMapServiceImageryProvider({
          url: "https://bhuvan-vec2.nrsc.gov.in/bhuvan/wms",
          layers: "lulc:BR_LULC50K_1112",
          parameters: { format: "image/png", transparent: true },
        });
      }
    } catch {
      window.dispatchEvent(
        new CustomEvent("geoai:gis-layer-status", {
          detail: {
            source: "satellite",
            level: "warning",
            message: `${label || "Satellite"} provider could not be initialized.`,
          },
        }),
      );
      return;
    }

    if (!provider) return;

    const typedProvider = provider as {
      errorEvent?: { addEventListener?: (cb: () => void) => () => void };
    };
    let errorNotified = false;
    const removeErrorListener = typedProvider.errorEvent?.addEventListener?.(() => {
      if (errorNotified) return;
      errorNotified = true;
      window.dispatchEvent(
        new CustomEvent("geoai:gis-layer-status", {
          detail: {
            source: "satellite",
            level: "warning",
            message: `${label} tiles temporarily unreachable or blocked by CORS.`,
          },
        }),
      );
    });

    const layer = viewer.imageryLayers.addImageryProvider(provider);
    layer.alpha = useProjectStore.getState().satelliteOpacity;
    satelliteOverlayLayerRef.current = layer;
    viewer.scene.requestRender();

    return () => {
      removeErrorListener?.();
      if (satelliteOverlayLayerRef.current === layer && !viewer.isDestroyed?.()) {
        viewer.imageryLayers.remove(layer, true);
        satelliteOverlayLayerRef.current = null;
      }
    };
  }, [loaded, satelliteLayer, basemap]);

  useEffect(() => {
    const viewer = viewerRef.current;
    const layer = satelliteOverlayLayerRef.current;
    if (!viewer || !layer || viewer.isDestroyed?.()) return;
    layer.alpha = satelliteOpacity;
    viewer.scene.requestRender();
  }, [loaded, satelliteOpacity]);

  // Zero-API-key Real-World Terrain Relief Overlay (AWS Terrain Normals -> directional hillshade).
  useEffect(() => {
    const viewer = viewerRef.current;
    const Cesium = cesiumRef.current;
    if (!viewer || !Cesium || !loaded) return;

    const prev = terrainReliefLayerRef.current;
    if (prev && !viewer.isDestroyed?.()) {
      viewer.imageryLayers.remove(prev, true);
      terrainReliefLayerRef.current = null;
    }

    if (!terrainReliefEnabled) {
      viewer.scene.requestRender();
      return;
    }

    const getSunAngles = () => {
      try {
        const sunInertial = Cesium.Simon1994PlanetaryPositions?.computeSunPositionInEarthInertialFrame?.(viewer.clock.currentTime);
        const icrfToFixed = Cesium.Transforms?.computeIcrfToCentralBodyFixedMatrix?.(viewer.clock.currentTime);
        if (sunInertial && icrfToFixed) {
          const sunFixed = Cesium.Matrix3.multiplyByVector(icrfToFixed, sunInertial, new Cesium.Cartesian3());
          const enuMatrix = Cesium.Transforms.eastNorthUpToFixedFrame(Cesium.Cartesian3.fromDegrees(previewLng, previewLat, 0));
          const fixedToEnu = Cesium.Matrix4.inverse(enuMatrix, new Cesium.Matrix4());
          const sunEnu = Cesium.Matrix4.multiplyByPointAsVector(fixedToEnu, Cesium.Cartesian3.normalize(sunFixed, new Cesium.Cartesian3()), new Cesium.Cartesian3());
          const angles = sunAnglesFromEnu(sunEnu.x, sunEnu.y, sunEnu.z);
          if (angles.elevation > 5) {
            return { azimuthDeg: angles.azimuth, elevationDeg: angles.elevation };
          }
        }
      } catch {
        /* fallback to crisp NW architectural sun angle */
      }
      return { azimuthDeg: 315, elevationDeg: 38 };
    };

    const provider = createTerrainReliefImageryProvider(Cesium, {
      getSunAngles,
      onTileError: () => {
        window.dispatchEvent(
          new CustomEvent("geoai:gis-layer-status", {
            detail: {
              source: "satellite",
              level: "warning",
              message: "Real-World Terrain Relief tiles temporarily unreachable.",
            },
          }),
        );
      },
    });

    const layer = viewer.imageryLayers.addImageryProvider(provider);
    layer.alpha = 1.0;
    terrainReliefLayerRef.current = layer;
    viewer.scene.requestRender();

    return () => {
      if (terrainReliefLayerRef.current === layer && !viewer.isDestroyed?.()) {
        viewer.imageryLayers.remove(layer, true);
        terrainReliefLayerRef.current = null;
      }
    };
  }, [loaded, terrainReliefEnabled, basemap, previewLat, previewLng]);

  useEffect(() => {
    const viewer = viewerRef.current;
    const layer = terrainReliefLayerRef.current;
    if (!viewer || !layer || viewer.isDestroyed?.()) return;
    layer.alpha = terrainReliefOpacity;
    viewer.scene.requestRender();
  }, [loaded, terrainReliefOpacity]);

  // Reality Capture & Scan Loader (3D Gaussian Splatting / LiDAR 3D Tiles 1.1 & local .glb/.gltf)
  useEffect(() => {
    const viewer = viewerRef.current;
    const Cesium = cesiumRef.current;
    if (!viewer || !Cesium || !loaded) return;

    const removeActive = () => {
      const active = realityCapturePrimitiveRef.current;
      if (active && !viewer.isDestroyed?.()) {
        viewer.scene.primitives.remove(active.primitive);
      }
      realityCapturePrimitiveRef.current = null;
    };

    const sourceUrl =
      realityCapture.sourceType === "tileset"
        ? realityCapture.tilesetUrl.trim()
        : (realityCapture.localMeshUrl ?? "");

    if (!realityCapture.enabled || !sourceUrl) {
      removeActive();
      viewer.scene.requestRender();
      return;
    }

    const sourceKey = `${realityCapture.sourceType}:${sourceUrl}`;
    if (realityCapturePrimitiveRef.current?.key === sourceKey) {
      return;
    }

    removeActive();
    let cancelled = false;

    const rcSnapshot = useProjectStore.getState().realityCapture;
    const lat = rcSnapshot.anchorLat ?? centerLat;
    const lng = rcSnapshot.anchorLng ?? centerLng;
    const alt = rcSnapshot.anchorAltM;
    const baseFrame = Cesium.Transforms.headingPitchRollToFixedFrame(
      Cesium.Cartesian3.fromDegrees(lng, lat, alt),
      new Cesium.HeadingPitchRoll(Cesium.Math.toRadians(rcSnapshot.headingDeg), 0, 0),
    );
    const modelMatrix = Cesium.Matrix4.multiplyByUniformScale(
      baseFrame,
      rcSnapshot.scale,
      new Cesium.Matrix4(),
    );

    void (async () => {
      try {
        if (realityCapture.sourceType === "tileset") {
          const tileset = await Cesium.Cesium3DTileset.fromUrl(sourceUrl, { modelMatrix });
          if (cancelled || viewer.isDestroyed?.()) {
            tileset?.destroy?.();
            return;
          }
          viewer.scene.primitives.add(tileset);
          const stTiles = useProjectStore.getState();
          const activeSec =
            stTiles.compareActive && stTiles.compareMode === "split_wipe"
              ? afterClippingPlanesRef.current
              : sectionClippingPlanesRef.current?.enabled
                ? sectionClippingPlanesRef.current
                : undefined;
          if (activeSec && "clippingPlanes" in tileset) {
            tileset.clippingPlanes = activeSec;
          }
          realityCapturePrimitiveRef.current = { kind: "tileset", key: sourceKey, primitive: tileset };
          viewer.scene.requestRender();
        } else {
          const model = await Cesium.Model.fromGltfAsync({
            url: sourceUrl,
            modelMatrix,
            scale: 1,
          });
          if (cancelled || viewer.isDestroyed?.()) {
            model?.destroy?.();
            return;
          }
          viewer.scene.primitives.add(model);
          const stModel = useProjectStore.getState();
          const activeSec =
            stModel.compareActive && stModel.compareMode === "split_wipe"
              ? afterClippingPlanesRef.current
              : sectionClippingPlanesRef.current?.enabled
                ? sectionClippingPlanesRef.current
                : undefined;
          if (activeSec && "clippingPlanes" in model) {
            model.clippingPlanes = activeSec;
          }
          realityCapturePrimitiveRef.current = { kind: "glb", key: sourceKey, primitive: model };
          viewer.scene.requestRender();
        }
      } catch (err) {
        if (!cancelled) {
          window.dispatchEvent(
            new CustomEvent("geoai:gis-layer-status", {
              detail: {
                source: "reality_capture",
                level: "warning",
                message:
                  err instanceof Error
                    ? `Reality capture failed to load: ${err.message}`
                    : "Reality capture scan failed to load.",
              },
            }),
          );
        }
      }
    })();

    return () => {
      cancelled = true;
      removeActive();
    };
  }, [
    loaded,
    realityCapture.enabled,
    realityCapture.sourceType,
    realityCapture.tilesetUrl,
    realityCapture.localMeshUrl,
    centerLat,
    centerLng,
  ]);

  // Live georeferencing matrix + LiDAR PointCloudShading & Cesium3DTileStyle updates
  useEffect(() => {
    const viewer = viewerRef.current;
    const Cesium = cesiumRef.current;
    const active = realityCapturePrimitiveRef.current;
    if (!viewer || !Cesium || !loaded || !active || viewer.isDestroyed?.()) return;

    const lat = realityCapture.anchorLat ?? centerLat;
    const lng = realityCapture.anchorLng ?? centerLng;
    const baseFrame = Cesium.Transforms.headingPitchRollToFixedFrame(
      Cesium.Cartesian3.fromDegrees(lng, lat, realityCapture.anchorAltM),
      new Cesium.HeadingPitchRoll(Cesium.Math.toRadians(realityCapture.headingDeg), 0, 0),
    );
    const modelMatrix = Cesium.Matrix4.multiplyByUniformScale(
      baseFrame,
      realityCapture.scale,
      new Cesium.Matrix4(),
    );

    active.primitive.modelMatrix = modelMatrix;

    if (active.kind === "tileset") {
      const tileset = active.primitive;
      if (tileset.pointCloudShading) {
        tileset.pointCloudShading.attenuation = realityCapture.pointCloudMode;
        tileset.pointCloudShading.eyeDomeLighting = realityCapture.pointCloudMode;
        tileset.pointCloudShading.eyeDomeLightingStrength = 1.0;
        tileset.pointCloudShading.maximumAttenuation = realityCapture.pointSize;
      }
      if (realityCapture.colorMode === "elevation") {
        tileset.style = new Cesium.Cesium3DTileStyle({
          pointSize: String(realityCapture.pointSize),
          color: {
            conditions: [
              ["${POSITION}.z >= 25", "color('#ef4444')"],
              ["${POSITION}.z >= 15", "color('#f59e0b')"],
              ["${POSITION}.z >= 5", "color('#10b981')"],
              ["true", "color('#3b82f6')"],
            ],
          },
        });
      } else {
        tileset.style = new Cesium.Cesium3DTileStyle({
          pointSize: String(realityCapture.pointSize),
        });
      }
    }
    viewer.scene.requestRender();
  }, [
    loaded,
    centerLat,
    centerLng,
    realityCapture.anchorLat,
    realityCapture.anchorLng,
    realityCapture.anchorAltM,
    realityCapture.headingDeg,
    realityCapture.scale,
    realityCapture.pointCloudMode,
    realityCapture.pointSize,
    realityCapture.colorMode,
  ]);

  // Fetch project Drone DEM metadata + raster grid
  useEffect(() => {
    if (!loaded || !projectId || localSandbox) return;
    let cancelled = false;
    void getSurveyDem(projectId)
      .then((res) => {
        if (!cancelled) {
          setSurveyDemData(res.available && res.dem ? res.dem : null);
        }
      })
      .catch(() => {
        if (!cancelled) setSurveyDemData(null);
      });
    return () => {
      cancelled = true;
    };
  }, [loaded, projectId, localSandbox, surveyDemVersion]);

  // Render toggleable shaded elevation relief / grid mesh overlay for uploaded Drone DEM
  useEffect(() => {
    const viewer = viewerRef.current;
    const Cesium = cesiumRef.current;
    if (!viewer || !Cesium || !loaded) return;

    const prev = surveyDemLayerRef.current;
    if (prev && !viewer.isDestroyed?.()) {
      viewer.imageryLayers.remove(prev, true);
      surveyDemLayerRef.current = null;
    }

    if (!surveyDemData || !surveyDemVisible || !projectId || localSandbox) {
      viewer.scene.requestRender();
      return;
    }

    const { rows, cols, grid, min_elevation_m: minZ, max_elevation_m: maxZ, bounds } = surveyDemData;
    if (rows < 2 || cols < 2) return;

    const canvas = document.createElement("canvas");
    canvas.width = cols;
    canvas.height = rows;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const img = ctx.createImageData(cols, rows);
    const span = Math.max(0.01, maxZ - minZ);
    for (let r = 0; r < rows; r += 1) {
      for (let c = 0; c < cols; c += 1) {
        const val = grid[r]?.[c];
        const idx = (r * cols + c) * 4;
        if (val === null || val === undefined) {
          img.data[idx + 3] = 0;
          continue;
        }
        const t = Math.min(1, Math.max(0, (val - minZ) / span));
        // Hypsometric terrain ramp (deep teal -> emerald -> amber -> terracotta)
        const red = Math.round(t < 0.5 ? 20 + t * 2 * 200 : 220 + (t - 0.5) * 2 * 25);
        const green = Math.round(t < 0.5 ? 140 + t * 2 * 60 : 200 - (t - 0.5) * 2 * 115);
        const blue = Math.round(t < 0.5 ? 170 - t * 2 * 110 : 60 - (t - 0.5) * 2 * 30);

        // Simple NW hillshade approximation
        const dzdx = (grid[r]?.[Math.min(cols - 1, c + 1)] ?? val) - (grid[r]?.[Math.max(0, c - 1)] ?? val);
        const dzdy = (grid[Math.min(rows - 1, r + 1)]?.[c] ?? val) - (grid[Math.max(0, r - 1)]?.[c] ?? val);
        const shade = Math.min(1.2, Math.max(0.65, 0.95 - (dzdx - dzdy) / (span * 0.35 + 0.1)));

        const isGridLine = r % Math.max(4, Math.floor(rows / 12)) === 0 || c % Math.max(4, Math.floor(cols / 12)) === 0;
        const gridBoost = isGridLine ? 0.86 : 1.0;

        img.data[idx] = Math.min(255, Math.round(red * shade * gridBoost));
        img.data[idx + 1] = Math.min(255, Math.round(green * shade * gridBoost));
        img.data[idx + 2] = Math.min(255, Math.round(blue * shade * gridBoost));
        img.data[idx + 3] = 205;
      }
    }
    ctx.putImageData(img, 0, 0);

    const provider = new Cesium.SingleTileImageryProvider({
      url: canvas.toDataURL("image/png"),
      rectangle: Cesium.Rectangle.fromDegrees(bounds.west, bounds.south, bounds.east, bounds.north),
    });
    const layer = viewer.imageryLayers.addImageryProvider(provider);
    layer.alpha = 0.72;
    surveyDemLayerRef.current = layer;
    viewer.scene.requestRender();

    return () => {
      if (surveyDemLayerRef.current === layer && !viewer.isDestroyed?.()) {
        viewer.imageryLayers.remove(layer, true);
        surveyDemLayerRef.current = null;
      }
    };
  }, [loaded, surveyDemData, surveyDemVisible, basemap, projectId, localSandbox]);

  // 4D Construction Sequencing Playback (advances Stage 0..5 smoothly)
  useEffect(() => {
    if (!loaded || simMode !== "4d" || !isPlaying4D) return;
    let rafId = 0;
    let lastAdvance = performance.now();
    const tick = (now: number) => {
      if (now - lastAdvance >= 1400) {
        lastAdvance = now;
        const curr = useProjectStore.getState().constructionPhaseIndex;
        if (curr >= 5) {
          setIsPlaying4D(false);
          return;
        }
        setConstructionPhaseIndex(curr + 1);
      }
      rafId = window.requestAnimationFrame(tick);
    };
    rafId = window.requestAnimationFrame(tick);
    return () => window.cancelAnimationFrame(rafId);
  }, [loaded, simMode, isPlaying4D, setConstructionPhaseIndex, setIsPlaying4D]);

  // Driver-Eye Alignment Fly-Through (SampledPositionProperty + VelocityOrientationProperty)
  useEffect(() => {
    const viewer = viewerRef.current;
    const Cesium = cesiumRef.current;
    if (!viewer || !Cesium || !loaded) return;

    if (simMode !== "flythrough") {
      flythroughPathRef.current = null;
      const saved = savedFlythroughCameraRef.current;
      if (saved && !viewer.isDestroyed?.()) {
        viewer.camera.setView({
          destination: saved.position,
          orientation: { direction: saved.direction, up: saved.up },
        });
        savedFlythroughCameraRef.current = null;
        viewer.scene.requestRender();
      }
      return;
    }

    if (!savedFlythroughCameraRef.current) {
      savedFlythroughCameraRef.current = {
        position: viewer.camera.positionWC.clone(),
        direction: viewer.camera.directionWC.clone(),
        up: viewer.camera.upWC.clone(),
      };
    }

    const eyeElevation = displayElevation + 1.5;
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const waypoints: any[] = [];
    if (alignment?.type === "LineString" && Array.isArray(alignment.coordinates) && alignment.coordinates.length >= 2) {
      for (const coord of alignment.coordinates) {
        if (Array.isArray(coord) && coord.length >= 2) {
          waypoints.push(Cesium.Cartesian3.fromDegrees(Number(coord[0]), Number(coord[1]), eyeElevation));
        }
      }
    } else if (editableModel?.components?.length) {
      const originLng = acceptedPlacement?.longitude ?? (editableModel.origin.lng || centerLng);
      const originLat = acceptedPlacement?.latitude ?? (editableModel.origin.lat || centerLat);
      const enu = Cesium.Transforms.eastNorthUpToFixedFrame(
        Cesium.Cartesian3.fromDegrees(originLng, originLat, eyeElevation),
      );
      const spanX = editableBounds.x[1] - editableBounds.x[0];
      const spanY = editableBounds.y[1] - editableBounds.y[0];
      const midZ = Math.max(1.5, editableBounds.z[1] * 0.45 + 1.5);
      const steps = 12;
      for (let i = 0; i <= steps; i += 1) {
        const t = i / steps;
        const lx = spanX >= spanY ? editableBounds.x[0] + t * spanX : (editableBounds.x[0] + editableBounds.x[1]) / 2;
        const ly = spanY > spanX ? editableBounds.y[0] + t * spanY : (editableBounds.y[0] + editableBounds.y[1]) / 2;
        waypoints.push(
          Cesium.Matrix4.multiplyByPoint(enu, new Cesium.Cartesian3(lx, ly, midZ), new Cesium.Cartesian3()),
        );
      }
    }

    if (waypoints.length < 2) return;

    let totalMeters = 0;
    const cumDistances = [0];
    for (let i = 1; i < waypoints.length; i += 1) {
      totalMeters += Cesium.Cartesian3.distance(waypoints[i - 1], waypoints[i]);
      cumDistances.push(totalMeters);
    }
    if (totalMeters < 1) return;

    const speedMps = Math.max(5, flythroughSpeedKmh / 3.6);
    const durationSec = Math.max(2, totalMeters / speedMps);
    const startTime = Cesium.JulianDate.fromDate(new Date());
    const positionProp = new Cesium.SampledPositionProperty();
    for (let i = 0; i < waypoints.length; i += 1) {
      const sec = (cumDistances[i] / totalMeters) * durationSec;
      const sampleTime = Cesium.JulianDate.addSeconds(startTime, sec, new Cesium.JulianDate());
      positionProp.addSample(sampleTime, waypoints[i]);
    }
    const orientationProp = new Cesium.VelocityOrientationProperty(positionProp);

    flythroughPathRef.current = {
      positionProp,
      orientationProp,
      startTime,
      totalMeters,
      durationSec,
    };
    viewer.clock.startTime = startTime.clone();
    viewer.clock.stopTime = Cesium.JulianDate.addSeconds(startTime, durationSec, new Cesium.JulianDate());
    viewer.clock.currentTime = Cesium.JulianDate.addSeconds(
      startTime,
      useProjectStore.getState().flythroughProgress * durationSec,
      new Cesium.JulianDate(),
    );

    const applyCameraAtProgress = (progress: number) => {
      const path = flythroughPathRef.current;
      if (!path || viewer.isDestroyed?.()) return;
      const clamped = Math.min(1, Math.max(0, progress));
      const tSec = clamped * path.durationSec;
      const aheadSec = Math.min(path.durationSec, tSec + Math.min(0.6, path.durationSec * 0.04));
      const curTime = Cesium.JulianDate.addSeconds(path.startTime, tSec, new Cesium.JulianDate());
      const nxtTime = Cesium.JulianDate.addSeconds(path.startTime, aheadSec, new Cesium.JulianDate());
      const pos = path.positionProp.getValue(curTime);
      const ahead = path.positionProp.getValue(nxtTime);
      if (!pos) return;
      let direction = ahead
        ? Cesium.Cartesian3.subtract(ahead, pos, new Cesium.Cartesian3())
        : undefined;
      if (!direction || Cesium.Cartesian3.magnitude(direction) < 1e-4) {
        const prevSec = Math.max(0, tSec - 0.5);
        const prevTime = Cesium.JulianDate.addSeconds(path.startTime, prevSec, new Cesium.JulianDate());
        const prevPos = path.positionProp.getValue(prevTime);
        direction = prevPos
          ? Cesium.Cartesian3.subtract(pos, prevPos, new Cesium.Cartesian3())
          : viewer.camera.directionWC.clone();
      }
      Cesium.Cartesian3.normalize(direction, direction);
      const up = Cesium.Ellipsoid.WGS84.geodeticSurfaceNormal(pos, new Cesium.Cartesian3());
      viewer.camera.setView({ destination: pos, orientation: { direction, up } });
      viewer.scene.requestRender();
      setFlythroughHud({
        stationM: clamped * path.totalMeters,
        totalM: path.totalMeters,
        speedKmh: flythroughSpeedKmh,
        clearanceOk: true,
      });
    };

    applyCameraAtProgress(useProjectStore.getState().flythroughProgress);

    let rafId = 0;
    let lastTs = performance.now();
    const tick = (now: number) => {
      const dt = Math.min(0.1, (now - lastTs) / 1000);
      lastTs = now;
      if (useProjectStore.getState().flythroughPlaying && flythroughPathRef.current) {
        const curProg = useProjectStore.getState().flythroughProgress;
        const nextProg = curProg + dt / flythroughPathRef.current.durationSec;
        if (nextProg >= 1) {
          setFlythroughProgress(1);
          applyCameraAtProgress(1);
          setFlythroughPlaying(false);
          return;
        }
        setFlythroughProgress(nextProg);
        applyCameraAtProgress(nextProg);
      }
      rafId = window.requestAnimationFrame(tick);
    };
    rafId = window.requestAnimationFrame(tick);

    return () => {
      window.cancelAnimationFrame(rafId);
    };
  }, [
    loaded,
    simMode,
    flythroughSpeedKmh,
    alignment,
    editableModel,
    editableBounds,
    acceptedPlacement,
    centerLat,
    centerLng,
    displayElevation,
    setFlythroughHud,
    setFlythroughProgress,
    setFlythroughPlaying,
  ]);

  // Allow scrubbing Driver-Eye progress while paused
  useEffect(() => {
    const viewer = viewerRef.current;
    const Cesium = cesiumRef.current;
    const path = flythroughPathRef.current;
    if (!viewer || !Cesium || !loaded || simMode !== "flythrough" || flythroughPlaying || !path) return;
    const clamped = Math.min(1, Math.max(0, flythroughProgress));
    const tSec = clamped * path.durationSec;
    const aheadSec = Math.min(path.durationSec, tSec + Math.min(0.6, path.durationSec * 0.04));
    const curTime = Cesium.JulianDate.addSeconds(path.startTime, tSec, new Cesium.JulianDate());
    const nxtTime = Cesium.JulianDate.addSeconds(path.startTime, aheadSec, new Cesium.JulianDate());
    const pos = path.positionProp.getValue(curTime);
    const ahead = path.positionProp.getValue(nxtTime);
    if (!pos) return;
    let direction = ahead ? Cesium.Cartesian3.subtract(ahead, pos, new Cesium.Cartesian3()) : undefined;
    if (!direction || Cesium.Cartesian3.magnitude(direction) < 1e-4) {
      const prevTime = Cesium.JulianDate.addSeconds(path.startTime, Math.max(0, tSec - 0.5), new Cesium.JulianDate());
      const prevPos = path.positionProp.getValue(prevTime);
      direction = prevPos
        ? Cesium.Cartesian3.subtract(pos, prevPos, new Cesium.Cartesian3())
        : viewer.camera.directionWC.clone();
    }
    Cesium.Cartesian3.normalize(direction, direction);
    const up = Cesium.Ellipsoid.WGS84.geodeticSurfaceNormal(pos, new Cesium.Cartesian3());
    viewer.camera.setView({ destination: pos, orientation: { direction, up } });
    viewer.scene.requestRender();
    setFlythroughHud({
      stationM: clamped * path.totalMeters,
      totalM: path.totalMeters,
      speedKmh: flythroughSpeedKmh,
      clearanceOk: true,
    });
  }, [loaded, simMode, flythroughPlaying, flythroughProgress, flythroughSpeedKmh, setFlythroughHud]);

  // Flood & High-Water Level (HFL) Simulator + Live Bridge Soffit Freeboard
  useEffect(() => {
    const viewer = viewerRef.current;
    const Cesium = cesiumRef.current;
    if (!viewer || !Cesium || !loaded) return;

    const removeWater = () => {
      const prev = floodWaterPrimitiveRef.current;
      if (prev && !viewer.isDestroyed?.()) {
        viewer.scene.primitives.remove(prev);
      }
      floodWaterPrimitiveRef.current = null;
    };

    if (!floodEnabled) {
      removeWater();
      setFloodFreeboardStatus(null);
      viewer.scene.requestRender();
      return;
    }

    removeWater();
    const baseElevationM = displayElevation;
    const waterElevationM = baseElevationM + floodOffsetM;

    // Build water footprint polygon from site boundary, 250 m alignment buffer, or 250 m site box
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const positions: any[] = [];
    if (boundary?.type === "Polygon" && Array.isArray((boundary.coordinates as number[][][])?.[0]) && (boundary.coordinates as number[][][])[0].length >= 3) {
      for (const pt of (boundary.coordinates as number[][][])[0]) {
        positions.push(Cesium.Cartesian3.fromDegrees(Number(pt[0]), Number(pt[1]), waterElevationM));
      }
    } else if (alignment?.type === "LineString" && Array.isArray(alignment.coordinates) && alignment.coordinates.length >= 2) {
      let minLng = Infinity, maxLng = -Infinity, minLat = Infinity, maxLat = -Infinity;
      for (const pt of alignment.coordinates) {
        minLng = Math.min(minLng, Number(pt[0]));
        maxLng = Math.max(maxLng, Number(pt[0]));
        minLat = Math.min(minLat, Number(pt[1]));
        maxLat = Math.max(maxLat, Number(pt[1]));
      }
      const padLat = 250 / 111320;
      const padLng = 250 / (111320 * Math.max(0.2, Math.cos((centerLat * Math.PI) / 180)));
      positions.push(
        Cesium.Cartesian3.fromDegrees(minLng - padLng, minLat - padLat, waterElevationM),
        Cesium.Cartesian3.fromDegrees(maxLng + padLng, minLat - padLat, waterElevationM),
        Cesium.Cartesian3.fromDegrees(maxLng + padLng, maxLat + padLat, waterElevationM),
        Cesium.Cartesian3.fromDegrees(minLng - padLng, maxLat + padLat, waterElevationM),
      );
    } else {
      const padLat = 250 / 111320;
      const padLng = 250 / (111320 * Math.max(0.2, Math.cos((centerLat * Math.PI) / 180)));
      positions.push(
        Cesium.Cartesian3.fromDegrees(centerLng - padLng, centerLat - padLat, waterElevationM),
        Cesium.Cartesian3.fromDegrees(centerLng + padLng, centerLat - padLat, waterElevationM),
        Cesium.Cartesian3.fromDegrees(centerLng + padLng, centerLat + padLat, waterElevationM),
        Cesium.Cartesian3.fromDegrees(centerLng - padLng, centerLat + padLat, waterElevationM),
      );
    }

    const waterMaterial = Cesium.Material.fromType("Water", {
      baseWaterColor: new Cesium.Color(0.05, 0.34, 0.45, 0.68),
      normalMap: Cesium.buildModuleUrl("Assets/Textures/waterNormals.jpg"),
      frequency: 180.0,
      animationSpeed: 0.015,
      amplitude: 2.5,
      specularIntensity: 0.5,
    });

    const primitive = viewer.scene.primitives.add(
      new Cesium.Primitive({
        geometryInstances: new Cesium.GeometryInstance({
          geometry: new Cesium.PolygonGeometry({
            polygonHierarchy: new Cesium.PolygonHierarchy(positions),
            height: waterElevationM,
            vertexFormat: Cesium.EllipsoidSurfaceAppearance.VERTEX_FORMAT,
          }),
        }),
        appearance: new Cesium.EllipsoidSurfaceAppearance({
          material: waterMaterial,
          aboveGround: true,
        }),
        asynchronous: false,
      }),
    );
    floodWaterPrimitiveRef.current = primitive;

    // Compute live Bridge Soffit Freeboard / Clearance from decks_slabs / girders
    let minSoffitLocalZ: number | null = null;
    if (editableModel?.components?.length) {
      for (const c of editableModel.components) {
        const cat = c.category.toLowerCase();
        const isDeckOrGirder =
          c.structural_tier === "decks_slabs" ||
          /deck|slab|girder|superstructure/.test(cat);
        if (!isDeckOrGirder) continue;
        const posZ = c.transform?.position?.[2] ?? 0;
        let halfH = 0;
        if (c.geometry.kind === "box") {
          halfH = (c.geometry.size?.[2] ?? c.geometry.height_m ?? 0) * 0.5;
        } else if (c.geometry.kind === "extrusion") {
          halfH = 0;
        } else if (c.geometry.kind === "cylinder") {
          halfH = c.geometry.radius_m ?? 0;
        }
        const soffitZ = posZ - halfH;
        minSoffitLocalZ = minSoffitLocalZ === null ? soffitZ : Math.min(minSoffitLocalZ, soffitZ);
      }
    }
    const soffitElevationM =
      minSoffitLocalZ !== null ? baseElevationM + minSoffitLocalZ : null;
    const freeboardM =
      soffitElevationM !== null ? soffitElevationM - waterElevationM : null;

    setFloodFreeboardStatus({
      freeboardM,
      waterElevationM,
      soffitElevationM,
    });

    let rafId = 0;
    const animateWater = () => {
      if (!viewer.isDestroyed?.()) {
        viewer.scene.requestRender();
        rafId = window.requestAnimationFrame(animateWater);
      }
    };
    rafId = window.requestAnimationFrame(animateWater);

    return () => {
      window.cancelAnimationFrame(rafId);
      removeWater();
    };
  }, [
    loaded,
    floodEnabled,
    floodOffsetM,
    boundary,
    alignment,
    centerLat,
    centerLng,
    displayElevation,
    editableModel,
    setFloodFreeboardStatus,
  ]);

  // 3D Earthwork Cut & Fill Grading Preview (ClippingPolygonCollection + Localized Graded Mesh)
  useEffect(() => {
    const viewer = viewerRef.current;
    const Cesium = cesiumRef.current;
    if (!viewer || !Cesium || !loaded) return;

    const cleanupGrading = () => {
      const prev = gradingMeshPrimitiveRef.current;
      if (prev && !viewer.isDestroyed?.()) {
        viewer.scene.primitives.remove(prev);
      }
      gradingMeshPrimitiveRef.current = null;
      if (!viewer.isDestroyed?.()) {
        viewer.scene.globe.clippingPolygons = undefined as unknown as import("cesium").ClippingPolygonCollection;
      }
    };

    if (!gradingPreviewEnabled) {
      cleanupGrading();
      setGradingMetrics(null);
      viewer.scene.requestRender();
      return;
    }

    cleanupGrading();
    let cancelled = false;

    const ringLngLat: Array<[number, number]> = [];
    if (boundary?.type === "Polygon" && Array.isArray((boundary.coordinates as number[][][])?.[0]) && (boundary.coordinates as number[][][])[0].length >= 3) {
      for (const pt of (boundary.coordinates as number[][][])[0]) {
        ringLngLat.push([Number(pt[0]), Number(pt[1])]);
      }
    } else if (alignment?.type === "LineString" && Array.isArray(alignment.coordinates) && alignment.coordinates.length >= 2) {
      let minLng = Infinity, maxLng = -Infinity, minLat = Infinity, maxLat = -Infinity;
      for (const pt of alignment.coordinates) {
        minLng = Math.min(minLng, Number(pt[0]));
        maxLng = Math.max(maxLng, Number(pt[0]));
        minLat = Math.min(minLat, Number(pt[1]));
        maxLat = Math.max(maxLat, Number(pt[1]));
      }
      const padLat = 120 / 111320;
      const padLng = 120 / (111320 * Math.max(0.2, Math.cos((centerLat * Math.PI) / 180)));
      ringLngLat.push(
        [minLng - padLng, minLat - padLat],
        [maxLng + padLng, minLat - padLat],
        [maxLng + padLng, maxLat + padLat],
        [minLng - padLng, maxLat + padLat],
      );
    } else {
      const padLat = 120 / 111320;
      const padLng = 120 / (111320 * Math.max(0.2, Math.cos((centerLat * Math.PI) / 180)));
      ringLngLat.push(
        [centerLng - padLng, centerLat - padLat],
        [centerLng + padLng, centerLat - padLat],
        [centerLng + padLng, centerLat + padLat],
        [centerLng - padLng, centerLat + padLat],
      );
    }

    let west = Infinity, east = -Infinity, south = Infinity, north = -Infinity;
    for (const [lng, lat] of ringLngLat) {
      west = Math.min(west, lng);
      east = Math.max(east, lng);
      south = Math.min(south, lat);
      north = Math.max(north, lat);
    }

    // Apply ClippingPolygonCollection inside grading footprint
    if (typeof Cesium.ClippingPolygonCollection === "function" && typeof Cesium.ClippingPolygon === "function") {
      const clipPositions = ringLngLat.map(([lng, lat]) => Cesium.Cartesian3.fromDegrees(lng, lat));
      viewer.scene.globe.clippingPolygons = new Cesium.ClippingPolygonCollection({
        polygons: [new Cesium.ClippingPolygon({ positions: clipPositions })],
        inverse: false,
      });
    }

    void (async () => {
      const gridN = 20;
      const cartos: import("cesium").Cartographic[] = [];
      for (let r = 0; r < gridN; r += 1) {
        const v = r / (gridN - 1);
        const lat = south + v * (north - south);
        for (let c = 0; c < gridN; c += 1) {
          const u = c / (gridN - 1);
          const lng = west + u * (east - west);
          cartos.push(Cesium.Cartographic.fromDegrees(lng, lat));
        }
      }

      let sampledHeights: number[] = [];
      try {
        if (viewer.terrainProvider && typeof Cesium.sampleTerrainMostDetailed === "function") {
          const sampled = await Cesium.sampleTerrainMostDetailed(viewer.terrainProvider, cartos);
          sampledHeights = sampled.map((pt: { height?: number }) =>
            Number.isFinite(pt?.height) ? Number(pt.height) : displayElevation,
          );
        }
      } catch {
        sampledHeights = [];
      }

      if (cancelled || viewer.isDestroyed?.()) return;

      // Fallback / micro-relief if ellipsoid or flat terrain returns uniform values
      const naturalZ = new Float64Array(gridN * gridN);
      let minSample = Infinity, maxSample = -Infinity;
      for (let i = 0; i < gridN * gridN; i += 1) {
        const h = sampledHeights[i] ?? displayElevation;
        naturalZ[i] = h;
        minSample = Math.min(minSample, h);
        maxSample = Math.max(maxSample, h);
      }
      if (maxSample - minSample < 0.1) {
        for (let r = 0; r < gridN; r += 1) {
          const v = r / (gridN - 1) - 0.5;
          for (let c = 0; c < gridN; c += 1) {
            const u = c / (gridN - 1) - 0.5;
            naturalZ[r * gridN + c] = displayElevation + 2.2 * (u + 0.6 * v);
          }
        }
      }

      let sumZ = 0;
      for (let i = 0; i < naturalZ.length; i += 1) sumZ += naturalZ[i];
      const balancedDatum = sumZ / naturalZ.length;
      const targetDatumM = balancedDatum + targetDatumOffsetM;

      const widthM = Math.max(10, (east - west) * 111320 * Math.cos((centerLat * Math.PI) / 180));
      const heightM = Math.max(10, (north - south) * 111320);
      const cellArea = (widthM / (gridN - 1)) * (heightM / (gridN - 1));

      let cutM3 = 0;
      let fillM3 = 0;
      const positions = new Float64Array(gridN * gridN * 3);
      const colors = new Float32Array(gridN * gridN * 4);

      for (let r = 0; r < gridN; r += 1) {
        const v = r / (gridN - 1);
        const lat = south + v * (north - south);
        const edgeY = Math.min(v, 1 - v);
        for (let c = 0; c < gridN; c += 1) {
          const u = c / (gridN - 1);
          const lng = west + u * (east - west);
          const edgeX = Math.min(u, 1 - u);
          const edgeDist = Math.min(edgeX, edgeY);
          // Flat graded pad across inner 70% (edgeDist >= 0.15), benched side-slope to natural ground
          const blend = Math.min(1, Math.max(0, edgeDist / 0.15));
          const nat = naturalZ[r * gridN + c];
          const graded = nat + blend * (targetDatumM - nat);
          const deltaZ = graded - nat;

          if (deltaZ < 0) cutM3 += Math.abs(deltaZ) * cellArea;
          else fillM3 += deltaZ * cellArea;

          const p = Cesium.Cartesian3.fromDegrees(lng, lat, graded);
          const idx = r * gridN + c;
          positions[idx * 3] = p.x;
          positions[idx * 3 + 1] = p.y;
          positions[idx * 3 + 2] = p.z;

          let cr = 0.82, cg = 0.81, cb = 0.79;
          if (showCutFillHeatmap) {
            if (deltaZ < -0.15) {
              const t = Math.min(1, Math.abs(deltaZ) / 3.0);
              cr = 0.85 + 0.11 * t;
              cg = 0.45 - 0.22 * t;
              cb = 0.40 - 0.18 * t;
            } else if (deltaZ > 0.15) {
              const t = Math.min(1, deltaZ / 3.0);
              cr = 0.16 - 0.11 * t;
              cg = 0.65 - 0.08 * t;
              cb = 0.68 + 0.12 * t;
            }
          }
          colors[idx * 4] = cr;
          colors[idx * 4 + 1] = cg;
          colors[idx * 4 + 2] = cb;
          colors[idx * 4 + 3] = 1.0;
        }
      }

      const indices: number[] = [];
      for (let r = 0; r < gridN - 1; r += 1) {
        for (let c = 0; c < gridN - 1; c += 1) {
          const i0 = r * gridN + c;
          const i1 = i0 + 1;
          const i2 = i0 + gridN;
          const i3 = i2 + 1;
          indices.push(i0, i1, i2, i1, i3, i2);
        }
      }

      const sphere = Cesium.BoundingSphere.fromVertices(positions);
      const geometry = new Cesium.Geometry({
        attributes: Object.assign(new Cesium.GeometryAttributes(), {
          position: new Cesium.GeometryAttribute({
            componentDatatype: Cesium.ComponentDatatype.DOUBLE,
            componentsPerAttribute: 3,
            values: positions,
          }),
          color: new Cesium.GeometryAttribute({
            componentDatatype: Cesium.ComponentDatatype.FLOAT,
            componentsPerAttribute: 4,
            values: colors,
          }),
        }),
        indices: new Uint32Array(indices),
        primitiveType: Cesium.PrimitiveType.TRIANGLES,
        boundingSphere: sphere,
      });
      Cesium.GeometryPipeline.computeNormal(geometry);

      const primitive = viewer.scene.primitives.add(
        new Cesium.Primitive({
          geometryInstances: new Cesium.GeometryInstance({ geometry }),
          appearance: new Cesium.PerInstanceColorAppearance({
            translucent: false,
            closed: false,
          }),
          asynchronous: false,
        }),
      );
      gradingMeshPrimitiveRef.current = primitive;
      setGradingMetrics({
        cutM3: Math.round(cutM3),
        fillM3: Math.round(fillM3),
        netBalanceM3: Math.round(cutM3 - fillM3),
        datumM: Number(targetDatumM.toFixed(2)),
      });
      viewer.scene.requestRender();
    })();

    return () => {
      cancelled = true;
      cleanupGrading();
    };
  }, [
    loaded,
    gradingPreviewEnabled,
    targetDatumOffsetM,
    showCutFillHeatmap,
    boundary,
    alignment,
    centerLat,
    centerLng,
    displayElevation,
    setGradingMetrics,
  ]);

  // Click-to-inspect imported IFC BIM overlay elements
  useEffect(() => {
    const viewer = viewerRef.current;
    const Cesium = cesiumRef.current;
    if (!viewer || !Cesium || !loaded) return;
    if (!realityCapture.enabled || !realityCapture.ifcElements?.length) {
      return;
    }

    const handler = new Cesium.ScreenSpaceEventHandler(viewer.scene.canvas);
    handler.setInputAction((movement: { position: { x: number; y: number } }) => {
      const pick = viewer.scene.pick(movement.position);
      const active = realityCapturePrimitiveRef.current;
      if (!pick || !active || pick.primitive !== active.primitive) {
        return;
      }
      const elements = useProjectStore.getState().realityCapture.ifcElements ?? [];
      const nodeName =
        (pick.detail?.node?._node?.name as string | undefined) ||
        (pick.node?.name as string | undefined) ||
        "";
      const match =
        elements.find((el) => el.nodeName === nodeName || (nodeName && nodeName.includes(el.ifcType))) ??
        elements[0];
      if (match) {
        setInspectedIfcElement({
          ifcType: match.ifcType,
          name: match.name,
          globalId: match.globalId,
          properties: match.properties,
        });
      }
    }, Cesium.ScreenSpaceEventType.LEFT_CLICK);

    return () => {
      handler.destroy();
    };
  }, [loaded, realityCapture.enabled, realityCapture.ifcElements]);

  // Crisp Zoom-Independent Vector Tiles (MapLibre / Protomaps)
  useEffect(() => {
    const viewer = viewerRef.current;
    const Cesium = cesiumRef.current;
    if (!viewer || !Cesium || !loaded) return;

    const prev = vectorTileLayerRef.current;
    if (prev && !viewer.isDestroyed?.()) {
      viewer.imageryLayers.remove(prev.layer, true);
      prev.provider.destroy();
      vectorTileLayerRef.current = null;
    }

    if (!vectorTilesEnabled) {
      viewer.scene.requestRender();
      return;
    }

    const provider = createVectorTileImageryProvider(Cesium, {
      visibility: useProjectStore.getState().vectorLayers,
      onError: (msg) => {
        window.dispatchEvent(
          new CustomEvent("geoai:gis-layer-status", {
            detail: { source: "satellite", level: "warning", message: msg },
          }),
        );
      },
    });
    const layer = viewer.imageryLayers.addImageryProvider(provider);
    vectorTileLayerRef.current = { layer, provider };
    viewer.scene.requestRender();

    return () => {
      if (vectorTileLayerRef.current?.layer === layer && !viewer.isDestroyed?.()) {
        viewer.imageryLayers.remove(layer, true);
        provider.destroy();
        vectorTileLayerRef.current = null;
      }
    };
  }, [loaded, vectorTilesEnabled, basemap]);

  useEffect(() => {
    const entry = vectorTileLayerRef.current;
    const viewer = viewerRef.current;
    if (!entry || !viewer || viewer.isDestroyed?.()) return;
    entry.provider.setLayerVisibility(vectorLayers);
    viewer.scene.requestRender();
  }, [vectorLayers]);

  // Watershed & Spatial Clash Engine (Backend GeoJSON + Live Turf.js buffer/clash preview)
  useEffect(() => {
    const viewer = viewerRef.current;
    const Cesium = cesiumRef.current;
    if (!viewer || !Cesium || !loaded) return;

    const removeHazards = () => {
      const prev = hazardsDataSourceRef.current;
      if (prev && !viewer.isDestroyed?.()) {
        viewer.dataSources.remove(prev, true);
      }
      hazardsDataSourceRef.current = null;
    };

    if (!spatialHazardsEnabled) {
      removeHazards();
      setSpatialHazardSummary(null);
      viewer.scene.requestRender();
      return;
    }

    let cancelled = false;
    void (async () => {
      const mergedFeatures: Array<{
        type: "Feature";
        geometry: Record<string, unknown>;
        properties: SpatialHazardProperties;
      }> = [];
      const summary: Record<string, number> = {
        waterway_catchment: 0,
        steep_slope: 0,
        corridor_clash: 0,
        building_setback: 0,
      };

      if (projectId && !localSandbox) {
        try {
          const remote = await fetchSpatialHazards(projectId, waterwayBufferM);
          if (!cancelled && remote?.features) {
            for (const f of remote.features) {
              if (hazardLayers[f.properties.hazard_type]) {
                mergedFeatures.push(f);
                summary[f.properties.hazard_type] = (summary[f.properties.hazard_type] ?? 0) + 1;
              }
            }
          }
        } catch {
          // Fall back to client-side Turf.js live calculation below
        }
      }

      // Live client-side @turf/turf buffer & clash preview for immediate drag/draw feedback
      const activeGeom = boundary ?? alignment;
      if (activeGeom && (activeGeom.type === "Polygon" || activeGeom.type === "LineString")) {
        try {
          const siteFeat = turf.feature(activeGeom as GeoJSON.Polygon | GeoJSON.LineString);
          const corridor =
            activeGeom.type === "LineString"
              ? turf.buffer(siteFeat, 12, { units: "meters" })
              : siteFeat;
          const setback = turf.buffer(corridor ?? siteFeat, 6, { units: "meters" });

          if (hazardLayers.waterway_catchment) {
            for (const wf of waterFeatures) {
              const buf = turf.buffer(wf as unknown as GeoJSON.Feature, waterwayBufferM, { units: "meters" });
              if (buf && setback && turf.booleanIntersects(buf, setback)) {
                summary.waterway_catchment += 1;
                mergedFeatures.push({
                  type: "Feature",
                  geometry: buf.geometry as unknown as Record<string, unknown>,
                  properties: {
                    hazard_type: "waterway_catchment",
                    severity: "info",
                    title: `Waterway Buffer: ${String((wf.properties as Record<string, unknown>)?.name || "Watercourse")}`,
                    station_or_area: `${Math.round(turf.area(buf)).toLocaleString()} m²`,
                    rule_or_threshold: `${waterwayBufferM} m Turf Live Buffer`,
                    mitigation: "Preliminary guidance: keep foundations outside riparian buffer and check HFL freeboard.",
                  },
                });
              }
            }
          }

          if (hazardLayers.corridor_clash) {
            for (const rf of roadFeatures) {
              if (corridor && turf.booleanIntersects(rf as unknown as GeoJSON.Feature, corridor)) {
                const clashPoly = turf.buffer(rf as unknown as GeoJSON.Feature, 4, { units: "meters" });
                if (clashPoly) {
                  summary.corridor_clash += 1;
                  mergedFeatures.push({
                    type: "Feature",
                    geometry: clashPoly.geometry as unknown as Record<string, unknown>,
                    properties: {
                      hazard_type: "corridor_clash",
                      severity: "critical",
                      title: `Corridor Crossing: ${String((rf.properties as Record<string, unknown>)?.name || "Road")}`,
                      station_or_area: "Live Alignment Crossing",
                      rule_or_threshold: "5.5 m Vertical Clearance",
                      mitigation: "Preliminary guidance: provide clear span or grade separation.",
                    },
                  });
                }
              }
            }
          }

          if (hazardLayers.building_setback) {
            for (const bf of buildingFeatures) {
              if (setback && turf.booleanIntersects(bf as unknown as GeoJSON.Feature, setback)) {
                summary.building_setback += 1;
                mergedFeatures.push({
                  type: "Feature",
                  geometry: bf.geometry as unknown as Record<string, unknown>,
                  properties: {
                    hazard_type: "building_setback",
                    severity: "critical",
                    title: `Building Setback: ${String((bf.properties as Record<string, unknown>)?.name || "Structure")}`,
                    station_or_area: `${Math.round(turf.area(bf as unknown as GeoJSON.Feature)).toLocaleString()} m²`,
                    rule_or_threshold: "6 m Setback Conflict",
                    mitigation: "Preliminary guidance: adjust boundary/alignment or verify right-of-way.",
                  },
                });
              }
            }
          }
        } catch {
          // ignore malformed transient draw geometry
        }
      }

      if (cancelled || viewer.isDestroyed?.()) return;

      removeHazards();
      setSpatialHazardSummary(summary);
      if (!mergedFeatures.length) {
        viewer.scene.requestRender();
        return;
      }

      const ds = await Cesium.GeoJsonDataSource.load(
        { type: "FeatureCollection", features: mergedFeatures },
        { clampToGround: true },
      );
      if (cancelled || viewer.isDestroyed?.()) return;

      for (const entity of ds.entities.values) {
        const props = entity.properties?.getValue(viewer.clock.currentTime) as
          | SpatialHazardProperties
          | undefined;
        const sev = props?.severity ?? "info";
        const fillCss =
          sev === "critical" ? "#e11d48" : sev === "warning" ? "#f59e0b" : "#06b6d4";
        if (entity.polygon) {
          entity.polygon.material = new Cesium.ColorMaterialProperty(
            Cesium.Color.fromCssColorString(fillCss).withAlpha(0.38),
          );
          entity.polygon.outline = new Cesium.ConstantProperty(true);
          entity.polygon.outlineColor = new Cesium.ConstantProperty(
            Cesium.Color.fromCssColorString(fillCss).withAlpha(0.9),
          );
        }
      }

      await viewer.dataSources.add(ds);
      hazardsDataSourceRef.current = ds;
      viewer.scene.requestRender();
    })();

    return () => {
      cancelled = true;
      removeHazards();
    };
  }, [
    loaded,
    spatialHazardsEnabled,
    waterwayBufferM,
    hazardLayers,
    projectId,
    localSandbox,
    boundary,
    alignment,
    roadFeatures,
    buildingFeatures,
    waterFeatures,
    setSpatialHazardSummary,
  ]);

  // Click-to-inspect draped hazard zones on Cesium terrain
  useEffect(() => {
    const viewer = viewerRef.current;
    const Cesium = cesiumRef.current;
    if (!viewer || !Cesium || !loaded || !spatialHazardsEnabled) return;

    const handler = new Cesium.ScreenSpaceEventHandler(viewer.scene.canvas);
    handler.setInputAction((movement: { position: { x: number; y: number } }) => {
      const pick = viewer.scene.pick(movement.position);
      const entity = pick?.id;
      const props = entity?.properties?.getValue?.(viewer.clock.currentTime) as
        | SpatialHazardProperties
        | undefined;
      if (props?.hazard_type) {
        setInspectedHazard(props);
      }
    }, Cesium.ScreenSpaceEventType.LEFT_CLICK);

    return () => handler.destroy();
  }, [loaded, spatialHazardsEnabled]);

  // Visual Realism: SSAO, Real Architectural Sun Shadows, and Image-Based Lighting (IBL)
  useEffect(() => {
    const viewer = viewerRef.current;
    const Cesium = cesiumRef.current;
    if (!viewer || !Cesium || !loaded || viewer.isDestroyed?.()) return;

    const effectiveQuality = resolveEffectiveQuality(graphicsQuality, hardwareRef.current);
    const isLow = effectiveQuality === "performance";
    const isLargeScene = (sandboxPickIndexRef.current?.count ?? 0) > 2000;
    const prevLargeScene = viewer.canvas.dataset.largeScene === "true";
    viewer.canvas.dataset.largeScene = isLargeScene ? "true" : "false";
    if (isLargeScene || prevLargeScene !== isLargeScene) {
      graphicsRef.current?.update();
    }

    // 1. Screen-Space Ambient Occlusion (SSAO)
    const ao = viewer.scene.postProcessStages?.ambientOcclusion;
    const aoSupported = Boolean(
      ao && Cesium.PostProcessStageLibrary?.isAmbientOcclusionSupported?.(viewer.scene),
    );
    if (ao) {
      if (!isLow && !isLargeScene && ssaoEnabled && aoSupported) {
        ao.enabled = true;
        if (ao.uniforms) {
          ao.uniforms.intensity = 2.4;
          ao.uniforms.bias = 0.1;
          ao.uniforms.lengthCap = 0.35;
          ao.uniforms.stepSize = 1.5;
          ao.uniforms.blurStepSize = 1.0;
        }
      } else {
        ao.enabled = false;
      }
      viewer.canvas.dataset.ssaoEnabled = String(Boolean(ao.enabled));
    }

    if (isLargeScene) {
      viewer.shadows = false;
      if (viewer.scene.postProcessStages?.fxaa) viewer.scene.postProcessStages.fxaa.enabled = false;
      viewer.resolutionScale = Math.min(viewer.resolutionScale, 1.0);
    }

    // 2. Image-Based Lighting (IBL) sky-dome + warm ground-bounce on loaded Models
    if (typeof Cesium.ImageBasedLighting === "function") {
      const coeffs = [
        new Cesium.Cartesian3(0.45, 0.52, 0.62), // L00: ambient sky/ground
        new Cesium.Cartesian3(0.18, 0.24, 0.32), // L1_1
        new Cesium.Cartesian3(0.22, 0.20, 0.17), // L10: warm ground bounce
        new Cesium.Cartesian3(-0.08, -0.06, -0.04), // L11
        new Cesium.Cartesian3(0.05, 0.06, 0.08),
        new Cesium.Cartesian3(-0.04, -0.03, -0.02),
        new Cesium.Cartesian3(0.06, 0.08, 0.10),
        new Cesium.Cartesian3(-0.03, -0.02, -0.01),
        new Cesium.Cartesian3(0.04, 0.05, 0.06),
      ];
      const ibl = new Cesium.ImageBasedLighting({
        sphericalHarmonicCoefficients: coeffs,
      });
      if (modelsRef.current.main) modelsRef.current.main.imageBasedLighting = ibl;
      if (realityCapturePrimitiveRef.current?.kind === "glb") {
        realityCapturePrimitiveRef.current.primitive.imageBasedLighting = ibl;
      }
    }

    // 3. World Map Terrain & Photorealistic 3D Tileset LOD (synchronized with ViewportLodSlice renderResolution)
    const lod = terrainLodSettings(graphicsQuality, hardwareRef.current);
    const resolutionSse = CESIUM_SSE_BY_RESOLUTION[renderResolution] ?? lod.globeMaxScreenSpaceError;
    const effectiveGlobeSse = isLargeScene
      ? Math.max(lod.globeMaxScreenSpaceError, resolutionSse, 4.0)
      : Math.max(lod.globeMaxScreenSpaceError, resolutionSse);
    const effectiveTilesSse = Math.max(lod.tilesetMaxScreenSpaceError, resolutionSse);
    if (viewer.scene.globe) {
      viewer.scene.globe.maximumScreenSpaceError = effectiveGlobeSse;
      viewer.scene.globe.tileCacheSize = lod.globeTileCacheSize;
    }
    applyPhotorealisticTilesQuality(photorealisticTilesRef.current, effectiveTilesSse);
    useProjectStore.getState().setLodMetrics({
      activeEngine: "cesium",
      lodTierLabel: LOD_TIER_LABEL_BY_RESOLUTION[renderResolution],
    });

    viewer.scene.requestRender();
  }, [loaded, graphicsQuality, hardwareProfile, ssaoEnabled, realityCapture.enabled, renderResolution, sandboxBuildEpoch]);

  useEffect(() => {
    const viewer = viewerRef.current;
    const Cesium = cesiumRef.current;
    if (!viewer || !Cesium || !loaded) return;
    if (terrainAnalysisMode === "contours") {
      viewer.scene.globe.material = Cesium.Material.fromType("ElevationContour", {
        spacing: contourSpacingM,
        width: 2.0,
        color: Cesium.Color.fromCssColorString("#ffffff").withAlpha(0.85),
      });
    } else if (terrainAnalysisMode === "slope") {
      const mat = Cesium.Material.fromType("SlopeRamp");
      const ramp = document.createElement("canvas");
      ramp.width = 256;
      ramp.height = 1;
      const ctx = ramp.getContext("2d");
      if (ctx) {
        const grad = ctx.createLinearGradient(0, 0, 256, 0);
        grad.addColorStop(0.0, "#10b981");
        grad.addColorStop(0.25, "#84cc16");
        grad.addColorStop(0.5, "#f59e0b");
        grad.addColorStop(0.75, "#f97316");
        grad.addColorStop(1.0, "#ef4444");
        ctx.fillStyle = grad;
        ctx.fillRect(0, 0, 256, 1);
        mat.uniforms.image = ramp;
      }
      viewer.scene.globe.material = mat;
    } else if (terrainAnalysisMode === "aspect") {
      const mat = Cesium.Material.fromType("AspectRamp");
      const ramp = document.createElement("canvas");
      ramp.width = 256;
      ramp.height = 1;
      const ctx = ramp.getContext("2d");
      if (ctx) {
        const grad = ctx.createLinearGradient(0, 0, 256, 0);
        grad.addColorStop(0.0, "#3b82f6");
        grad.addColorStop(0.25, "#10b981");
        grad.addColorStop(0.5, "#f59e0b");
        grad.addColorStop(0.75, "#8b5cf6");
        grad.addColorStop(1.0, "#3b82f6");
        ctx.fillStyle = grad;
        ctx.fillRect(0, 0, 256, 1);
        mat.uniforms.image = ramp;
      }
      viewer.scene.globe.material = mat;
    } else {
      viewer.scene.globe.material = undefined as unknown as import("cesium").Material;
    }
    viewer.scene.requestRender();
  }, [loaded, terrainAnalysisMode, contourSpacingM]);

  useEffect(() => {
    const viewer = viewerRef.current;
    const Cesium = cesiumRef.current;
    if (!viewer || !Cesium || !loaded) return;
    const ring = boundary?.type === "Polygon" ? (boundary.coordinates as number[][][])?.[0] : undefined;
    if (excavateSiteBoundary && ring && ring.length >= 3) {
      const flat = ring.flatMap(([lng, lat]) => [lng, lat]);
      const positions = Cesium.Cartesian3.fromDegreesArray(flat);
      viewer.scene.globe.clippingPolygons = new Cesium.ClippingPolygonCollection({
        polygons: [new Cesium.ClippingPolygon({ positions })],
      });
    } else {
      viewer.scene.globe.clippingPolygons = undefined as unknown as import("cesium").ClippingPolygonCollection;
    }
    viewer.scene.requestRender();
  }, [loaded, excavateSiteBoundary, boundary]);

  // Sample terrain elevations along the active alignment for the profile chart.
  useEffect(() => {
    const viewer = viewerRef.current;
    const Cesium = cesiumRef.current;
    if (!viewer || !Cesium || !loaded) return;
    if (alignment?.type !== "LineString" || !Array.isArray(alignment.coordinates) || alignment.coordinates.length < 2) {
      useProjectStore.getState().setAlignmentProfile([]);
      return;
    }
    const stations = sampleLineStations(alignment.coordinates as [number, number][], 40);
    if (stations.length === 0) return;
    let cancelled = false;
    const cartos = stations.map((s) => Cesium.Cartographic.fromDegrees(s.lng, s.lat));
    const applySampled = (heights: (number | null)[]) => {
      if (cancelled) return;
      const profile = stations.map((s, idx) => {
        const z = heights[idx];
        const prevZ = idx > 0 ? heights[idx - 1] : null;
        const dx = idx > 0 ? s.distanceM - stations[idx - 1].distanceM : 0;
        const gradePct = z !== null && prevZ !== null && dx > 0.1 ? ((z - prevZ) / dx) * 100 : null;
        return {
          distance_m: Math.round(s.distanceM * 10) / 10,
          elevation_m: z !== null ? Math.round(z * 100) / 100 : null,
          grade_pct: gradePct !== null ? Math.round(gradePct * 10) / 10 : null,
        };
      });
      useProjectStore.getState().setAlignmentProfile(profile);
    };
    void Cesium.sampleTerrainMostDetailed(viewer.terrainProvider, cartos)
      .then((sampled: Array<{ height?: number }>) => {
        applySampled(
          sampled.map((c, i) => {
            if (typeof c?.height === "number" && Number.isFinite(c.height)) return c.height;
            const g = viewer.scene.globe.getHeight(cartos[i]);
            return typeof g === "number" && Number.isFinite(g) ? g : null;
          }),
        );
      })
      .catch(() => {
        applySampled(
          cartos.map((c) => {
            const g = viewer.scene.globe.getHeight(c);
            return typeof g === "number" && Number.isFinite(g) ? g : null;
          }),
        );
      });
    return () => {
      cancelled = true;
    };
  }, [loaded, terrainEpoch, alignment, showElevationProfile]);

  // Sample terrain grid inside the site boundary for Cut & Fill earthwork estimates.
  useEffect(() => {
    const viewer = viewerRef.current;
    const Cesium = cesiumRef.current;
    if (!viewer || !Cesium || !loaded) return;
    const ring = boundary?.type === "Polygon" ? (boundary.coordinates as number[][][])?.[0] : undefined;
    if (!ring || ring.length < 3) {
      useProjectStore.getState().setEarthworkSamples(null);
      return;
    }
    const { points, cellAreaM2 } = generateBoundaryGrid(ring as [number, number][], 10);
    if (points.length === 0 || cellAreaM2 <= 0) {
      useProjectStore.getState().setEarthworkSamples(null);
      return;
    }
    let cancelled = false;
    const cartos = points.map(([lng, lat]) => Cesium.Cartographic.fromDegrees(lng, lat));
    const applyGrid = (elevationsM: number[]) => {
      if (cancelled || elevationsM.length === 0) return;
      const store = useProjectStore.getState();
      store.setEarthworkSamples({ elevationsM, cellAreaM2 });
      if (store.targetPadElevationM === null) {
        const mean = elevationsM.reduce((a, b) => a + b, 0) / elevationsM.length;
        if (Number.isFinite(mean)) store.setTargetPadElevationM(Math.round(mean * 10) / 10);
      }
    };
    void Cesium.sampleTerrainMostDetailed(viewer.terrainProvider, cartos)
      .then((sampled: Array<{ height?: number }>) => {
        const vals = sampled
          .map((c, i) => {
            if (typeof c?.height === "number" && Number.isFinite(c.height)) return c.height;
            const g = viewer.scene.globe.getHeight(cartos[i]);
            return typeof g === "number" && Number.isFinite(g) ? g : Number.NaN;
          })
          .filter((v) => Number.isFinite(v));
        applyGrid(vals);
      })
      .catch(() => {
        const vals = cartos
          .map((c) => {
            const g = viewer.scene.globe.getHeight(c);
            return typeof g === "number" && Number.isFinite(g) ? g : Number.NaN;
          })
          .filter((v) => Number.isFinite(v));
        applyGrid(vals);
      });
    return () => {
      cancelled = true;
    };
  }, [loaded, terrainEpoch, boundary]);

  // Render Flood/Water-Level plane and imported Survey CSV benchmark pins.
  useEffect(() => {
    const viewer = viewerRef.current;
    const Cesium = cesiumRef.current;
    if (!viewer || !Cesium || !loaded) return;
    let source = dataSourcesRef.current.get("engineering-overlays");
    if (!source) {
      source = new Cesium.CustomDataSource("engineering-overlays");
      dataSourcesRef.current.set("engineering-overlays", source);
      void viewer.dataSources.add(source);
    }
    source.entities.removeAll();

    if (waterLevelEnabled) {
      const padDeg = 0.0045;
      const ring = boundary?.type === "Polygon" ? (boundary.coordinates as number[][][])?.[0] : undefined;
      let minLng = centerLng - padDeg;
      let maxLng = centerLng + padDeg;
      let minLat = centerLat - padDeg;
      let maxLat = centerLat + padDeg;
      if (ring && ring.length >= 3) {
        minLng = Math.min(...ring.map((p) => p[0])) - 0.0015;
        maxLng = Math.max(...ring.map((p) => p[0])) + 0.0015;
        minLat = Math.min(...ring.map((p) => p[1])) - 0.0015;
        maxLat = Math.max(...ring.map((p) => p[1])) + 0.0015;
      }
      source.entities.add({
        id: "flood-water-plane",
        polygon: {
          hierarchy: Cesium.Cartesian3.fromDegreesArray([
            minLng, minLat,
            maxLng, minLat,
            maxLng, maxLat,
            minLng, maxLat,
          ]),
          height: waterLevelM,
          material: Cesium.Color.fromCssColorString("#0ea5e9").withAlpha(0.38),
          outline: true,
          outlineColor: Cesium.Color.fromCssColorString("#38bdf8").withAlpha(0.85),
        },
      });
    }

    surveyBenchmarks.forEach((bm, idx) => {
      const hasZ = typeof bm.elevationM === "number" && Number.isFinite(bm.elevationM);
      source!.entities.add({
        id: `survey-bm-${idx}`,
        position: hasZ
          ? Cesium.Cartesian3.fromDegrees(bm.lng, bm.lat, bm.elevationM!)
          : Cesium.Cartesian3.fromDegrees(bm.lng, bm.lat),
        point: {
          pixelSize: 8,
          color: Cesium.Color.fromCssColorString("#ffffff"),
          outlineColor: Cesium.Color.BLACK,
          outlineWidth: 1.5,
          heightReference: hasZ ? Cesium.HeightReference.NONE : Cesium.HeightReference.CLAMP_TO_GROUND,
          disableDepthTestDistance: Number.POSITIVE_INFINITY,
        },
        label: {
          text: hasZ ? `${bm.id} (${bm.elevationM!.toFixed(2)} m)` : bm.id,
          font: "600 11px sans-serif",
          fillColor: Cesium.Color.WHITE,
          outlineColor: Cesium.Color.BLACK,
          outlineWidth: 2,
          style: Cesium.LabelStyle.FILL_AND_OUTLINE,
          pixelOffset: new Cesium.Cartesian2(0, -14),
          heightReference: hasZ ? Cesium.HeightReference.NONE : Cesium.HeightReference.CLAMP_TO_GROUND,
          disableDepthTestDistance: Number.POSITIVE_INFINITY,
        },
      });
    });

    viewer.scene.requestRender();
  }, [loaded, waterLevelEnabled, waterLevelM, surveyBenchmarks, boundary, centerLng, centerLat]);

  // Vendor buildings use terrain-based heights. Site footprints stay clamped to the active ground.
  useEffect(() => {
    const viewer = viewerRef.current;
    const Cesium = cesiumRef.current;
    if (!viewer || !Cesium || !loaded) return;

    const enabled = photorealisticTilesOn;

    cesiumDevLog(
      "buildings",
      `Photorealistic 3D tiles ${enabled ? "rebuilding" : "off"}`,
    );

    let cancelled = false;

    void (async () => {
      if (!enabled) {
        photorealisticTilesRef.current = destroyPhotorealisticTiles(
          viewer,
          photorealisticTilesRef.current,
          "3D tiles disabled",
        );
        setBuildingStatus(null);
        return;
      }

      const nextState = await syncPhotorealisticTiles({
        viewer,
        Cesium,
        enabled: true,
        state: photorealisticTilesRef.current,
        runtime: mapRuntimeRef.current,
        isCurrent: () => !cancelled,
        onStatus: setBuildingStatus,
      });
      if (!cancelled && !viewer.isDestroyed()) {
        photorealisticTilesRef.current = nextState;
        setPhotorealisticTilesVisible(nextState, !modelViewRef.current && !viewer.scene.globe.translucency.enabled);
        viewer.scene.requestRender();
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [loaded, photorealisticTilesOn]);
  useEffect(() => {
    const viewer = viewerRef.current;
    const Cesium = cesiumRef.current;
    if (!viewer || !Cesium || !loaded) return;

    clearDs("roads");
    clearDs("buildings");
    clearDs("water");
    clearDs("trees");
    clearDs("pipeline");
    clearDs("construction");
    clearDs("labels");
    clearDs("project");

    const roadsDs = getDs(viewer, Cesium, "roads");
    const buildingsDs = getDs(viewer, Cesium, "buildings");
    const waterDs = getDs(viewer, Cesium, "water");
    const pipelineDs = getDs(viewer, Cesium, "pipeline");
    const constructionDs = getDs(viewer, Cesium, "construction");
    const projectDs = getDs(viewer, Cesium, "project");

    roadsDs.show = scene3dLayers.roads;
    buildingsDs.show = scene3dLayers.buildings;
    waterDs.show = scene3dLayers.water;
    pipelineDs.show = scene3dLayers.pipeline || scene3dLayers.drainage;
    constructionDs.show = scene3dLayers.construction;

    if (boundary?.type === "Polygon" && scene3dLayers.construction && drawingTool !== "edit-boundary") {
      const ring = (boundary.coordinates as [number, number][][])[0];
      const stroke = Cesium.Color.fromCssColorString(boundaryDraft ? "#fcd38a" : "#76c8b9");
      constructionDs.entities.add({
        id: "construction-boundary",
        name: "Construction zone",
        polygon: {
          hierarchy: Cesium.Cartesian3.fromDegreesArray(ring.flat()),
          material: stroke.withAlpha(boundaryDraft ? 0.13 : 0.055),
          // Cesium does not support polygon outlines when terrain-clamped.
          // The fill remains visible without producing a renderer warning.
          outline: false,
          height: 0,
          heightReference: autoSnapTerrain ? Cesium.HeightReference.CLAMP_TO_GROUND : Cesium.HeightReference.NONE,
        },
        properties: { layer: "construction", objectType: "Construction zone" },
        polyline: {
          positions: Cesium.Cartesian3.fromDegreesArray(ring.flat()),
          width: boundaryDraft ? 4 : 2.5,
          material: boundaryDraft ? new Cesium.PolylineDashMaterialProperty({ color: stroke, gapColor: Cesium.Color.fromCssColorString("#302a1e").withAlpha(0.65), dashLength: 18 })
            : new Cesium.PolylineOutlineMaterialProperty({ color: stroke, outlineColor: Cesium.Color.fromCssColorString("#18191c"), outlineWidth: 1 }),
          clampToGround: autoSnapTerrain,
        },
      });
    }

    roadFeatures.forEach((f, i) => {
      if (f.geometry.type !== "LineString") return;
      const coords = f.geometry.coordinates as [number, number][];
      const width = roadWidthM(f.properties ?? {}) || Number(f.properties?.width_m) || 7;
      const isSurvey = surveyMode && f.properties?.tier;
      const ring = corridorRing(coords, width);
      if (ring) {
        roadsDs.entities.add({
          id: `road-${i}`,
          name: String(f.properties?.name ?? `Road ${i + 1}`),
          polygon: {
            hierarchy: Cesium.Cartesian3.fromDegreesArray(ring.flat()),
            material: Cesium.Color.fromCssColorString(MAP_COLORS.road).withAlpha(
              isSurvey ? 0.95 : 0.92,
            ),
            height: 0.35,
            heightReference: Cesium.HeightReference.CLAMP_TO_GROUND,
          },
          properties: { ...f.properties, layer: "roads", objectType: isSurvey ? "Survey road" : "Road" },
        });
      } else {
        roadsDs.entities.add({
          id: `road-line-${i}`,
          polyline: {
            positions: Cesium.Cartesian3.fromDegreesArrayHeights(
              coords.flatMap(([lng, lat]) => [lng, lat, 0.35]),
            ),
            width: Math.max(4, width / 2),
            material: Cesium.Color.fromCssColorString(MAP_COLORS.road),
            clampToGround: true,
          },
          properties: { ...f.properties, layer: "roads", objectType: isSurvey ? "Survey road" : "Road" },
        });
      }
    });

    if (surveyMode && surveyLayers.surveyGcp && showMapLabels) {
      const gcpDs = getDs(viewer, Cesium, "labels");
      gcpDs.show = showMapLabels && !modelView;
      surveyGcpFeatures.forEach((f, i) => {
        if (f.geometry.type !== "Point") return;
        const [lng, lat] = f.geometry.coordinates as [number, number];
        gcpDs.entities.add({
          id: `gcp-${i}`,
          name: String(f.properties?.name ?? `GCP ${i + 1}`),
          position: Cesium.Cartesian3.fromDegrees(lng, lat, 0),
          point: {
            pixelSize: 10,
            color: Cesium.Color.fromCssColorString(MAP_COLORS.primary),
            outlineColor: Cesium.Color.fromCssColorString(MAP_COLORS.vertexStroke),
            outlineWidth: 2,
            heightReference: Cesium.HeightReference.CLAMP_TO_GROUND,
          },
          label: {
            text: String(f.properties?.name ?? "GCP"),
            font: "11px sans-serif",
            fillColor: Cesium.Color.fromCssColorString(MAP_COLORS.primary),
            pixelOffset: new Cesium.Cartesian2(0, -14),
            heightReference: Cesium.HeightReference.CLAMP_TO_GROUND,
          },
          properties: { layer: "gcp", objectType: "Ground control point" },
        });
      });
    }

    if (scene3dLayers.buildings) {
      buildingFeatures.forEach((f, i) => {
        if (f.geometry.type !== "Polygon") return;
        const ring = (f.geometry.coordinates as number[][][])[0];
        const height = estimateBuildingHeight(f.properties ?? {});
        buildingsDs.entities.add({
          id: `building-${i}`,
          name: String(f.properties?.name ?? f.properties?.["addr:street"] ?? `Building ${i + 1}`),
          polygon: {
            hierarchy: Cesium.Cartesian3.fromDegreesArray(ring.flat()),
            height: 0,
            heightReference: Cesium.HeightReference.CLAMP_TO_GROUND,
            extrudedHeight: height,
            extrudedHeightReference: Cesium.HeightReference.RELATIVE_TO_GROUND,
            material: Cesium.Color.fromCssColorString(MAP_COLORS.contextBuilding),
            // Terrain-clamped geometry cannot render entity outlines reliably.
            outline: false,
          },
          properties: { ...f.properties, layer: "buildings", objectType: "Building", heightM: height, heightSource: "OSM tags or estimated height; visual context" },
        });
      });
      if (buildingFeatures.length > 0) {
        cesiumDevLog("osm", `OSM extruded buildings created (${buildingFeatures.length})`);
      }
    }

    waterFeatures.forEach((f, i) => {
      if (f.geometry.type !== "LineString" && f.geometry.type !== "Polygon") return;
      if (f.geometry.type === "Polygon") {
        const ring = (f.geometry.coordinates as number[][][])[0];
        waterDs.entities.add({
          id: `water-${i}`,
          name: "Water body",
          polygon: {
            hierarchy: Cesium.Cartesian3.fromDegreesArray(ring.flat()),
            material: Cesium.Color.fromCssColorString(MAP_COLORS.water).withAlpha(0.55),
            height: 0,
            heightReference: Cesium.HeightReference.CLAMP_TO_GROUND,
          },
          properties: { layer: "water", objectType: "Water" },
        });
      }
    });

    if (alignment?.type === "LineString" && scene3dLayers.flyover && drawingTool !== "edit-alignment") {
      const coords = alignment.coordinates as [number, number][];
      const stroke = Cesium.Color.fromCssColorString(alignmentDraft ? "#fcd38a" : "#78ddd1");
      projectDs.entities.add({
        id: "alignment-centerline",
        name: "Alignment / flyover path",
        polyline: {
          positions: Cesium.Cartesian3.fromDegreesArray(coords.flat()),
          clampToGround: true,
          width: alignmentDraft ? 4 : 3,
          material: alignmentDraft ? new Cesium.PolylineDashMaterialProperty({ color: stroke, gapColor: Cesium.Color.fromCssColorString("#302a1e").withAlpha(0.65), dashLength: 18 })
            : new Cesium.PolylineOutlineMaterialProperty({ color: stroke, outlineColor: Cesium.Color.fromCssColorString("#18191c"), outlineWidth: 1 }),
        },
        properties: { layer: "flyover", objectType: "Alignment" },
      });

      if (scene3dLayers.pipeline && !alignmentDraft) {
        pipelineDs.entities.add({
          id: "pipeline-under-alignment",
          name: "Pipeline (underground)",
          polylineVolume: {
            positions: Cesium.Cartesian3.fromDegreesArrayHeights(
              coords.flatMap(([lng, lat]) => [lng, lat, -3]),
            ),
            shape: computePipeShape(Cesium, 0.6),
            material: Cesium.Color.fromCssColorString(MAP_COLORS.water).withAlpha(0.85),
          },
          properties: { layer: "pipeline", objectType: "Pipeline", material: "HDPE" },
        });
      }
    }

    projectDs.show =
      scene3dLayers.flyover || scene3dLayers.bridge || scene3dLayers.excavation;
    viewer.scene.requestRender();

  }, [
    loaded,
    boundary,
    alignment,
    boundaryDraft,
    alignmentDraft,
    drawingTool,
    modelUrl,
    excavationUrl,
    centerLng,
    centerLat,
    roadFeatures,
    buildingFeatures,
    waterFeatures,
    surveyMode,
    surveyGcpFeatures,
    surveyLayers.surveyGcp,
    scene3dLayers,
    cesiumTool,
    terrainEpoch,
    showMapLabels,
    autoSnapTerrain,
    modelView,
  ]);

  // AI design GLB models (per-mesh layer visibility via node names)
  useEffect(() => {
    const viewer = viewerRef.current;
    const Cesium = cesiumRef.current;
    if (!viewer || !Cesium || !loaded) return;

    let cancelled = false;

    const destroyModel = (model: { destroy?: () => void; isDestroyed?: () => boolean } | null) => {
      if (!model) return;
      try {
        viewer.scene.primitives.remove(model);
        if (!model.isDestroyed?.()) model.destroy?.();
      } catch {
        /* viewer shutting down */
      }
    };

    (async () => {
      destroyModel(modelsRef.current.main);
      destroyModel(modelsRef.current.excav);
      modelsRef.current = { main: null, excav: null };

      const placement = acceptedPlacement
        ? { lng: acceptedPlacement.longitude, lat: acceptedPlacement.latitude, bearingRad: Cesium.Math.toRadians(acceptedPlacement.heading) }
        : editableModel && (editableModel.origin.lng !== 0 || editableModel.origin.lat !== 0) ? { lng: editableModel.origin.lng, lat: editableModel.origin.lat, bearingRad: Cesium.Math.toRadians(editableModel.origin.heading_deg) }
        : designModelAnchor(alignment ?? null, centerLng, centerLat);
      const groundHeight = displayElevation;
      const modelOpts = {
        shadows: Cesium.ShadowMode.ENABLED,
        minimumPixelSize: 0,
        silhouetteColor: Cesium.Color.fromCssColorString(MAP_COLORS.primary).withAlpha(0.4),
        silhouetteSize: 2,
      };

      const resolveFileUrl = (rawUrl: string) => {
        const apiBase = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8001").replace(/\/+$/, "");
        if (rawUrl.startsWith("/files/")) return `${apiBase}${rawUrl}`;
        return rawUrl.replace(/^https?:\/\/(?:localhost|127\.0\.0\.1):8001(?=\/files\/)/, apiBase);
      };

      if (!editableModel && modelUrl && scene3dLayers.flyover && (useModelLayers ? visibility.showProjectModel : layers.projectModel)) {
        try {
          const modelMatrix = buildDesignModelMatrix(
            Cesium,
            placement.lng,
            placement.lat,
            placement.bearingRad,
            groundHeight,
          );
          const model = await Cesium.Model.fromGltfAsync({
            url: resolveFileUrl(modelUrl),
            modelMatrix,
            ...modelOpts,
          });
          if (cancelled) {
            model.destroy();
            return;
          }
          viewer.scene.primitives.add(model);
          modelsRef.current.main = model;
          model.color = Cesium.Color.WHITE.withAlpha(modelOpacity);
          model.colorBlendMode = Cesium.ColorBlendMode.MIX;
          applyDesignMeshVisibilityWhenReady(
            model,
            useProjectStore.getState().designMeshCatalog,
            useProjectStore.getState().designMeshVisibility,
          );
        } catch (err) {
          console.warn("design model load skipped", err);
        }
      }

      const showExcav = useModelLayers ? visibility.showExcavation : layers.excavation;
      if (excavationUrl && scene3dLayers.excavation && showExcav) {
        try {
          const excavHeight = groundHeight + (cesiumTool === "exploded" ? -25 : 0);
          const excavMatrix = buildDesignModelMatrix(
            Cesium,
            placement.lng,
            placement.lat,
            placement.bearingRad,
            excavHeight,
          );
          const excav = await Cesium.Model.fromGltfAsync({
            url: resolveFileUrl(excavationUrl),
            modelMatrix: excavMatrix,
            ...modelOpts,
          });
          if (cancelled) {
            excav.destroy();
            return;
          }
          viewer.scene.primitives.add(excav);
          modelsRef.current.excav = excav;
          excav.color = Cesium.Color.WHITE.withAlpha(modelOpacity);
          excav.colorBlendMode = Cesium.ColorBlendMode.MIX;
          applyDesignMeshVisibilityWhenReady(
            excav,
            useProjectStore.getState().designMeshCatalog,
            useProjectStore.getState().designMeshVisibility,
          );
          if (!useProjectStore.getState().designMeshCatalog.length) {
            excav.show = useProjectStore.getState().designMeshVisibility.excavation !== false;
          }
        } catch (err) {
          console.warn("excavation model load skipped", err);
        }
      }
    })();

    return () => {
      cancelled = true;
      destroyModel(modelsRef.current.main);
      destroyModel(modelsRef.current.excav);
      modelsRef.current = { main: null, excav: null };
    };
  }, [
    loaded,
    projectId,
    effectiveScenarioId,
    modelRevisionId,
    modelUrl,
    excavationUrl,
    centerLng,
    centerLat,
    alignment,
    scene3dLayers.flyover,
    scene3dLayers.excavation,
    cesiumTool,
    useModelLayers,
    visibility.showProjectModel,
    visibility.showExcavation,
    layers.projectModel,
    layers.excavation,
    designMeshCatalog,
    designMeshVisibility,
    terrainEpoch,
    modelOpacity,
    editableModel,
    acceptedPlacement,
    displayElevation,
  ]);

  useEffect(() => {
    const Cesium = cesiumRef.current;
    if (!Cesium || !loaded) return;
    const alpha = Math.min(1, Math.max(0.2, modelOpacity));
    for (const model of [modelsRef.current.main, modelsRef.current.excav]) {
      if (!model) continue;
      model.color = Cesium.Color.WHITE.withAlpha(alpha);
      model.colorBlendMode = Cesium.ColorBlendMode.MIX;
    }
  }, [loaded, modelOpacity]);

  // Reuse the accepted anchor; terrain changes never relocate structures.
  useEffect(() => {
    const viewer = viewerRef.current;
    const Cesium = cesiumRef.current;
    if (!viewer || !Cesium || !loaded) return;

    let cancelled = false;

    void (async () => {
      const placement = acceptedPlacement
        ? { lng: acceptedPlacement.longitude, lat: acceptedPlacement.latitude, bearingRad: Cesium.Math.toRadians(acceptedPlacement.heading) }
        : editableModel && (editableModel.origin.lng !== 0 || editableModel.origin.lat !== 0) ? { lng: editableModel.origin.lng, lat: editableModel.origin.lat, bearingRad: Cesium.Math.toRadians(editableModel.origin.heading_deg) }
        : designModelAnchor(alignment ?? null, centerLng, centerLat);
      const groundHeight = displayElevation;
      if (cancelled) return;

      const { main, excav } = modelsRef.current;
      if (main && !main.isDestroyed?.()) {
        main.modelMatrix = buildDesignModelMatrix(
          Cesium,
          placement.lng,
          placement.lat,
          placement.bearingRad,
          groundHeight,
        );
      }
      if (excav && !excav.isDestroyed?.()) {
        excav.modelMatrix = buildDesignModelMatrix(
          Cesium,
          placement.lng,
          placement.lat,
          placement.bearingRad,
          groundHeight + (cesiumTool === "exploded" ? -25 : 0),
        );
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [
    loaded,
    centerLng,
    centerLat,
    alignment,
    terrainEpoch,
    cesiumTool,
    modelUrl,
    editableModel,
    acceptedPlacement,
    displayElevation,
  ]);

  useEffect(() => {
    if (!loaded) return;
    // Opaque context meshes can cover the translucent globe and the piles beneath it.
    const showContext = !modelView && !undergroundView && groundOpacity >= 1;
    setPhotorealisticTilesVisible(photorealisticTilesRef.current, photorealisticTilesOn && showContext);
    if (context3dTilesetRef.current) context3dTilesetRef.current.show = context3dTilesOn && showContext;
    viewerRef.current?.scene.requestRender();
  }, [loaded, modelView, undergroundView, groundOpacity, photorealisticTilesOn, context3dTilesOn]);

  // Layer visibility toggles without full rebuild (except buildings handled above on rebuild).
  useEffect(() => {
    if (!loaded) return;
    const map = dataSourcesRef.current;
    LAYER_DS.forEach((key) => {
      const ds = map.get(key);
      if (ds) ds.show = scene3dLayers[key];
    });
    const projectDs = map.get("project");
    if (projectDs) {
      projectDs.show = scene3dLayers.flyover || scene3dLayers.excavation;
    }

    viewerRef.current?.scene?.requestRender?.();

    const { main, excav } = modelsRef.current;
    if (main) {
      main.show = scene3dLayers.flyover && (useModelLayers ? visibility.showProjectModel : layers.projectModel);
      if (designMeshCatalog.length) {
        applyDesignMeshVisibilityWhenReady(main, designMeshCatalog, designMeshVisibility);
      }
    }
    if (excav) {
      const showExcav = useModelLayers ? visibility.showExcavation : layers.excavation;
      excav.show =
        scene3dLayers.excavation &&
        showExcav &&
        designMeshVisibility.excavation !== false;
      if (designMeshCatalog.length) {
        applyDesignMeshVisibilityWhenReady(excav, designMeshCatalog, designMeshVisibility);
      }
    }
  }, [loaded, scene3dLayers, visibility, layers.projectModel, layers.excavation, layers.tiles3d, useModelLayers, designMeshCatalog, designMeshVisibility, disableVendor3DTiles]);

  // Camera home
  const hasActiveProposalRef = useRef(false);
  hasActiveProposalRef.current = Boolean(editor?.platformPreview?.proposal || editor?.platformPreview?.specialist);
  const autoFitDocument = localSandbox || editor || !editableModel ? null : `${editableModel.project_id}:${effectiveScenarioId ?? editableModel.scenario_id}:${modelRevisionId ?? "none"}`;
  useEffect(() => {
    if (!loaded) return;
    if (hasActiveProposalRef.current) return;
    if ((localSandbox || modelViewRef.current || analysisOverlayActive.current) && sandboxFitRequest.current === fitRequest) return;
    sandboxFitRequest.current = fitRequest;
    fitCurrentView();
  }, [loaded, fitRequest, autoFitDocument, modelUrl, excavationUrl, localSandbox, terrainEpoch, displayElevation]);

  // Camera controls
  useEffect(() => {
    const viewer = viewerRef.current;
    const Cesium = cesiumRef.current;
    if (!viewer || !Cesium || !loaded) return;
    const ctrl = viewer.scene.screenSpaceCameraController;
    ctrl.enableRotate = cesiumTool === "orbit";
    ctrl.enableTranslate = cesiumTool === "pan" || cesiumTool === "orbit";
    ctrl.enableZoom = true;
    ctrl.enableTilt = cesiumTool === "orbit";
    if (cesiumTool === "zoom") {
      ctrl.enableRotate = false;
      ctrl.enableTranslate = false;
    }
  }, [cesiumTool, loaded]);

  // Draw and edit project geometry directly on the Cesium globe.
  useEffect(() => {
    if (!loaded || !drawingTool.startsWith("draw-") && !drawingTool.startsWith("edit-")) return;
    const viewer = viewerRef.current, C = cesiumRef.current;
    if (!viewer || !C) return;
    const editing = drawingTool.startsWith("edit-");
    const pen = drawingTool === "draw-line";
    const existingPoints = useProjectStore.getState().drawVertices;
    const sourceGeometry = drawingTool === "edit-boundary" ? geometryForEditing.current.boundary : geometryForEditing.current.alignment;
    let points = existingPoints.length ? existingPoints : editing ? geometryToVertices(sourceGeometry) : [];
    const source = new C.CustomDataSource("project-drawing");
    viewer.dataSources.add(source);
    const handler = new C.ScreenSpaceEventHandler(viewer.canvas);
    let dragging: number | null = null;
    let releaseDrawingCamera: (()=>void) | null = null;
    let originalDragPoints: [number,number][] | null = null;
    let cursor: [number, number] | null = null;
    let closeReady = false;
    const accent = C.Color.fromCssColorString("#ffffff");
    const ink = C.Color.fromCssColorString("#18191c");
    const guide = new C.PolylineDashMaterialProperty({ color: accent, gapColor: ink.withAlpha(0.55), dashLength: 15 });
    const stroke = new C.PolylineOutlineMaterialProperty({ color: accent, outlineColor: ink, outlineWidth: 1 });
    const tangents = new Map<[number, number], [number, number]>();
    let guideAnchor: [number, number] | undefined;
    let penDrag: { pointer: number; start: import("cesium").Cartesian2; anchor: [number, number]; previous: [number, number][];
      previousTangent?: [number, number]; direction: number; moved: boolean; release: () => void } | null = null;
    let hotHandle = -1;
    const windowPoint = ([lng, lat]: [number, number]) => {
      const cartographic = C.Cartographic.fromDegrees(lng, lat);
      const height = viewer.scene.globe.getHeight(cartographic) ?? 0;
      return C.SceneTransforms.worldToWindowCoordinates(viewer.scene, C.Cartesian3.fromDegrees(lng, lat, height));
    };
    const nearStart = (position: { x: number; y: number }) => {
      if (drawingTool !== "draw-polygon" || points.length < 3) return false;
      const start = windowPoint(points[0]);
      return !!start && Math.hypot(position.x - start.x, position.y - start.y) <= 18;
    };
    let lastClick: { x: number; y: number; at: number } | null = null;
    const pick = (position: { x: number; y: number }): [number, number] | null => {
      const ray = viewer.camera.getPickRay(position);
      const world = ray && viewer.scene.globe.pick(ray, viewer.scene) || viewer.camera.pickEllipsoid(position, C.Ellipsoid.WGS84);
      if (!world) return null;
      const cartographic = C.Cartographic.fromCartesian(world);
      return [C.Math.toDegrees(cartographic.longitude), C.Math.toDegrees(cartographic.latitude)];
    };
    const tangentEnds = (anchor: [number, number], tangent: [number, number]): [number, number][] =>
      [-1, 1].map(sign => [wrapLongitude(anchor[0] + sign * tangent[0]), anchor[1] + sign * tangent[1]]);
    const updatePen = (updateStroke = false) => {
      const line = (id: string, coords: [number, number][], width: number, material: import("cesium").MaterialProperty) => {
        const entity = source.entities.getById(id);
        if (coords.length < 2) { if (entity) source.entities.remove(entity); return; }
        const positions = C.Cartesian3.fromDegreesArray(coords.flat());
        if (entity?.polyline) entity.polyline.positions = new C.ConstantProperty(positions);
        else source.entities.add({ id, polyline: { positions, width, material, clampToGround: true } });
      };
      if (updateStroke) {
        line("pen-path", sampleAlignmentPen(points, tangents), 3.5, stroke);
        const tangent = guideAnchor && tangents.get(guideAnchor);
        const ends = guideAnchor && tangent ? tangentEnds(guideAnchor, tangent) : [];
        line("pen-tangent", ends, 2, stroke);
        for (let index = 0; index < 2; index++) {
          const id = `pen-control-${index}`;
          const entity = source.entities.getById(id);
          if (!ends[index]) { if (entity) source.entities.remove(entity); continue; }
          const position = C.Cartesian3.fromDegrees(...ends[index]);
          if (entity) entity.position = new C.ConstantPositionProperty(position);
          else source.entities.add({ id, position, point: { pixelSize: 7, color: accent, outlineColor: ink, outlineWidth: 1, heightReference: C.HeightReference.CLAMP_TO_GROUND } });
        }
      }
      line("draw-live-edge", cursor && points.length && !penDrag ? sampleAlignmentPen([points.at(-1)!, cursor], tangents) : [], 3, guide);
      viewer.scene.requestRender();
    };
    const redraw = () => {
      source.entities.removeAll();
      points.forEach((point, index) => source.entities.add({
        id: `draw-handle-${index}`, position: C.Cartesian3.fromDegrees(...point),
        point: { pixelSize: index === dragging || index === hotHandle || index === 0 && closeReady ? 16 : 10,
          color: index === 0 || index === dragging || index === hotHandle ? accent : C.Color.WHITE,
          outlineColor: ink, outlineWidth: 2, heightReference: C.HeightReference.CLAMP_TO_GROUND, disableDepthTestDistance: 0 },
        ...(!pen && (points.length <= 16 || index === 0 && closeReady) ? { label: {
          text: index === 0 && closeReady ? "Close boundary" : String(index + 1), font: "600 11px sans-serif",
          fillColor: C.Color.WHITE, showBackground: true, backgroundColor: ink.withAlpha(0.93),
          backgroundPadding: new C.Cartesian2(5, 3), pixelOffset: new C.Cartesian2(12, -14),
          heightReference: C.HeightReference.CLAMP_TO_GROUND, disableDepthTestDistance: 0,
        } } : {}),
      }));
      if (pen) {
        updatePen(true);
        useProjectStore.getState().setDrawVertices(points);
        return;
      }
      const opposite = points[1] ?? cursor;
      const rectangle = drawingTool === "draw-rectangle" && points.length && opposite ? geometryToVertices(rectangleFromCorners(points[0], opposite)) : null;
      const preview = rectangle ? [...rectangle, rectangle[0]] : editing && drawingTool === "edit-boundary" && points.length > 2 ? [...points, points[0]] : points;
      if (preview.length > 1) source.entities.add({ polyline: {
        positions: C.Cartesian3.fromDegreesArray(preview.flat()), width: 3.5,
        material: rectangle && points.length === 1 ? guide : stroke,
        clampToGround: true,
      } });
      // One dashed segment marks the prospective edge; never a second cursor-to-start line.
      if (!editing && !rectangle && cursor && points.length) source.entities.add({ id: "draw-live-edge", polyline: { positions: C.Cartesian3.fromDegreesArray([points.at(-1)!, closeReady ? points[0] : cursor].flat()), width: 3, material: guide, clampToGround: true } });
      const areaPoints = rectangle || (drawingTool === "draw-polygon" || drawingTool === "edit-boundary" ? points : []);
      if (areaPoints.length >= 3 && !boundaryError(verticesToPolygon(areaPoints))) source.entities.add({ polygon: { hierarchy: C.Cartesian3.fromDegreesArray(areaPoints.flat()), material: accent.withAlpha(0.09), heightReference: C.HeightReference.CLAMP_TO_GROUND } });
      viewer.canvas.dataset.boundaryCloseReady = String(closeReady);
      useProjectStore.getState().setDrawVertices(points);
      viewer.scene.requestRender();
    };
    const finish = () => {
      const { activeTool, drawVertices } = useProjectStore.getState();
      if (penDrag || activeTool !== drawingTool) return;
      points = drawVertices.filter((point, index) => index === 0 || point[0] !== drawVertices[index - 1][0] || point[1] !== drawVertices[index - 1][1]);
      const polygon = drawingTool === "draw-polygon" || drawingTool === "edit-boundary";
      let geometry: GeoJSONGeometry | null = null;
      if (polygon && points.length >= 3) geometry = verticesToPolygon(points);
      else if (drawingTool === "draw-rectangle" && points.length >= 2) geometry = rectangleFromCorners(points[0], points.at(-1)!);
      else if (drawingTool === "draw-corridor" && points.length >= 2) geometry = corridorFromLine(points, useProjectStore.getState().corridorWidthM);
      else if (points.length >= 2 && !polygon) geometry = verticesToLine(pen ? sampleAlignmentPen(points, tangents) : points);
      if (!geometry) { useProjectStore.setState({drawingError: polygon ? "Place at least three distinct vertices before finishing." : "Place at least two points before finishing."}); return; }
      const kind = polygon || drawingTool === "draw-rectangle" || drawingTool === "draw-corridor" ? "boundary" : "alignment";
      const error = kind === "boundary" ? boundaryError(geometry) : alignmentError(geometry);
      useProjectStore.setState({ drawingError: error });
      if (error) return;
      useProjectStore.getState().finishDrawing({ kind, geometry });
    };
    const snapPoint = (screenPos: { x: number; y: number }, raw: [number, number]): [number, number] => {
      if (!useProjectStore.getState().drawOrthoSnap) return raw;
      for (const candidate of points) {
        const win = C.SceneTransforms.worldToWindowCoordinates(viewer.scene, C.Cartesian3.fromDegrees(...candidate));
        if (win && Math.hypot(win.x - screenPos.x, win.y - screenPos.y) <= 12) return candidate;
      }
      if (points.length === 0 || drawingTool === "draw-rectangle") return raw;
      const last = points[points.length - 1];
      const lat1 = (last[1] * Math.PI) / 180;
      const lng1 = (last[0] * Math.PI) / 180;
      const lat2 = (raw[1] * Math.PI) / 180;
      const lng2 = (raw[0] * Math.PI) / 180;
      const dLat = lat2 - lat1;
      const dLng = lng2 - lng1;
      const a = Math.sin(dLat / 2) ** 2 + Math.cos(lat1) * Math.cos(lat2) * Math.sin(dLng / 2) ** 2;
      const d = 2 * Math.atan2(Math.sqrt(a), Math.sqrt(Math.max(0, 1 - a)));
      if (d <= 0) return raw;
      const y = Math.sin(dLng) * Math.cos(lat2);
      const x = Math.cos(lat1) * Math.sin(lat2) - Math.sin(lat1) * Math.cos(lat2) * Math.cos(dLng);
      const brngDeg = (Math.atan2(y, x) * 180) / Math.PI;
      const snappedRad = (Math.round(brngDeg / 45) * 45 * Math.PI) / 180;
      const sLat = Math.asin(Math.sin(lat1) * Math.cos(d) + Math.cos(lat1) * Math.sin(d) * Math.cos(snappedRad));
      const sLng = lng1 + Math.atan2(Math.sin(snappedRad) * Math.sin(d) * Math.cos(lat1), Math.cos(d) - Math.sin(lat1) * Math.sin(sLat));
      return [(sLng * 180) / Math.PI, (sLat * 180) / Math.PI];
    };
    redraw();
    handler.setInputAction((click: { position: { x: number; y: number } }) => {
      if (editing || pen) return;
      if (nearStart(click.position)) { finish(); return; }
      // Cesium dispatches both clicks before a double-click. Ignore the second
      // within the same pixel neighbourhood, rather than relying on geographic equality.
      const now = performance.now();
      if (lastClick && now-lastClick.at < 400 && Math.hypot(click.position.x-lastClick.x,click.position.y-lastClick.y) < 5) return;
      lastClick = { ...click.position, at: now };
      const rawPoint = pick(click.position);
      const point = rawPoint ? snapPoint(click.position, rawPoint) : null;
      if (point) { points = [...points, point]; useProjectStore.setState({ drawingError: null }); redraw(); if (drawingTool === "draw-rectangle" && points.length === 2) finish(); }
    }, C.ScreenSpaceEventType.LEFT_CLICK);
    handler.setInputAction(finish, C.ScreenSpaceEventType.LEFT_DOUBLE_CLICK);
    const handleAt = (position: { x: number; y: number }) => {
      const entity = viewer.scene.pick(position)?.id;
      let index = typeof entity?.id === "string" && entity.id.startsWith("draw-handle-") ? Number(entity.id.slice(12)) : -1;
      if (index < 0 && entity?.properties?.getValue?.(viewer.clock.currentTime)?.editableComponentId) return -1;
      // Request-render scenes can receive pointer input before the new handle
      // primitives reach the GPU pick buffer. Use the displayed vertex position
      // as a bounded fallback so a drag never turns into an accidental orbit.
      if (index < 0) {
        let nearest = 14;
        points.forEach((point, candidate) => {
          const screen = windowPoint(point);
          if (!screen) return;
          const distance = Math.hypot(screen.x - position.x, screen.y - position.y);
          if (distance < nearest) { nearest = distance; index = candidate; }
        });
      }
      return index >= points.length ? -1 : index;
    };
    const highlightHandle = (index: number) => {
      if (index === hotHandle) return;
      const previous = source.entities.getById(`draw-handle-${hotHandle}`)?.point;
      if (previous) {
        previous.pixelSize = new C.ConstantProperty(10);
        previous.color = new C.ConstantProperty(hotHandle === 0 ? accent : C.Color.WHITE);
      }
      hotHandle = index;
      const handle = source.entities.getById(`draw-handle-${hotHandle}`)?.point;
      if (handle) {
        handle.pixelSize = new C.ConstantProperty(16);
        handle.color = new C.ConstantProperty(accent);
        viewer.canvas.dataset.siteHandle = "true";
      } else delete viewer.canvas.dataset.siteHandle;
      viewer.scene.requestRender();
    };
    const penPosition = (event: PointerEvent) => {
      const rect = viewer.canvas.getBoundingClientRect();
      return new C.Cartesian2(event.clientX - rect.left, event.clientY - rect.top);
    };
    const penDown = (event: PointerEvent) => {
      if (event.button !== 0 || penDrag || viewer.canvas.dataset.mouseOwner || useProjectStore.getState().activeTool !== drawingTool) return;
      const position = penPosition(event);
      const raw = pick(position);
      if (!raw) return;
      const activeTangent = guideAnchor && tangents.get(guideAnchor);
      const control = guideAnchor && activeTangent ? tangentEnds(guideAnchor, activeTangent).findIndex(point => {
        const screen = windowPoint(point);
        return screen && C.Cartesian2.distance(position, screen) <= 10;
      }) : -1;
      const existing = control === -1 ? points[handleAt(position)] : guideAnchor;
      const anchor = existing ?? snapPoint(position, raw);
      event.preventDefault();
      event.stopImmediatePropagation();
      viewer.canvas.focus({ preventScroll: true });
      viewer.camera.cancelFlight();
      viewer.canvas.setPointerCapture(event.pointerId);
      penDrag = { pointer: event.pointerId, start: position, anchor, previous: points, previousTangent: tangents.get(anchor),
        direction: control === 0 ? -1 : 1, moved: false, release: cameraLease(viewer.scene.screenSpaceCameraController) };
      viewer.canvas.dataset.mouseOwner = "drawing";
      guideAnchor = anchor;
      cursor = null;
      if (!existing) points = [...points, anchor];
      useProjectStore.setState({ drawingError: null });
      redraw();
    };
    const penMove = (event: PointerEvent) => {
      if (!penDrag || penDrag.pointer !== event.pointerId) return;
      event.stopImmediatePropagation();
      const position = penPosition(event);
      if (!penDrag.moved && C.Cartesian2.distance(position, penDrag.start) < 4) return;
      const point = pick(position);
      if (!point) return;
      penDrag.moved = true;
      const { anchor, direction } = penDrag;
      const maxLatitudeDelta = 90 - Math.abs(anchor[1]);
      const center = windowPoint(anchor);
      if (center && C.Cartesian2.distance(position, center) < 4) tangents.delete(anchor);
      else tangents.set(anchor, [
        wrapLongitude(point[0] - anchor[0]) * direction,
        C.Math.clamp((point[1] - anchor[1]) * direction, -maxLatitudeDelta, maxLatitudeDelta),
      ]);
      updatePen(true);
    };
    const endPenDrag = (cancel: boolean) => {
      const active = penDrag;
      if (!active) return;
      penDrag = null;
      active.release();
      if (viewer.isDestroyed()) return;
      delete viewer.canvas.dataset.mouseOwner;
      if (viewer.canvas.hasPointerCapture(active.pointer)) viewer.canvas.releasePointerCapture(active.pointer);
      if (cancel) {
        points = active.previous;
        if (active.previousTangent) tangents.set(active.anchor, active.previousTangent);
        else tangents.delete(active.anchor);
        guideAnchor = points.includes(active.anchor) ? active.anchor : points.at(-1);
        redraw();
      }
    };
    const penUp = (event: PointerEvent) => {
      if (penDrag?.pointer !== event.pointerId) return;
      penMove(event);
      endPenDrag(false);
    };
    const penCancel = () => endPenDrag(true);
    const penLeave = () => { if (!penDrag) { cursor = null; updatePen(); } };
    if (pen) {
      viewer.canvas.addEventListener("pointerdown", penDown, true);
      viewer.canvas.addEventListener("pointermove", penMove, true);
      viewer.canvas.addEventListener("pointerup", penUp, true);
      viewer.canvas.addEventListener("pointercancel", penCancel);
      viewer.canvas.addEventListener("lostpointercapture", penCancel);
      viewer.canvas.addEventListener("pointerleave", penLeave);
      window.addEventListener("blur", penCancel);
    }
    handler.setInputAction((click: { position: { x: number; y: number } }) => {
      if (!editing || viewer.canvas.dataset.mouseOwner) return;
      const index = handleAt(click.position);
      if (index >= 0) { dragging = index; highlightHandle(index); originalDragPoints=points.map(p=>[...p] as [number,number]); releaseDrawingCamera=cameraLease(viewer.scene.screenSpaceCameraController); viewer.canvas.dataset.mouseOwner="drawing"; }
    }, C.ScreenSpaceEventType.LEFT_DOWN);
    handler.setInputAction((motion: { endPosition: { x: number; y: number } }) => {
      if (pen) {
        if (penDrag || viewer.canvas.dataset.mouseOwner) return;
        const raw = pick(motion.endPosition);
        cursor = raw && snapPoint(motion.endPosition, raw);
        updatePen();
        return;
      }
      if (editing && dragging === null) {
        highlightHandle(handleAt(motion.endPosition));
        return;
      }
      const rawPoint = pick(motion.endPosition);
      if (!rawPoint) return;
      const point = editing ? rawPoint : snapPoint(motion.endPosition, rawPoint);
      if (dragging !== null) { points = points.map((p,i) => i === dragging ? point : p); useProjectStore.setState({ drawingError: null }); }
      else if (!editing) {
        cursor = point;
        const wasCloseReady = closeReady;
        closeReady = nearStart(motion.endPosition);
        // Preserve committed edges while the cursor moves. Recreating every
        // terrain-clamped entity on each motion makes the perimeter flicker.
        const liveEdge = source.entities.getById("draw-live-edge");
        if (drawingTool !== "draw-rectangle" && wasCloseReady === closeReady && liveEdge?.polyline) {
          liveEdge.polyline.positions = new C.ConstantProperty(C.Cartesian3.fromDegreesArray([points.at(-1)!, closeReady ? points[0] : cursor].flat()));
          viewer.scene.requestRender();
        } else redraw();
        return;
      }
      else return;
      redraw();
    }, C.ScreenSpaceEventType.MOUSE_MOVE);
    const releaseDrag = () => { if(dragging===null)return; dragging = null; originalDragPoints=null; releaseDrawingCamera?.(); releaseDrawingCamera=null; if (!viewer.isDestroyed()) delete viewer.canvas.dataset.mouseOwner; };
    const cancelDrag = () => { if(originalDragPoints){points=originalDragPoints;redraw();} releaseDrag(); };
    handler.setInputAction(releaseDrag, C.ScreenSpaceEventType.LEFT_UP);
    window.addEventListener("pointerup", releaseDrag);
    window.addEventListener("blur", cancelDrag);
    viewer.canvas.addEventListener("pointercancel",cancelDrag);
    const keyboard = (event: KeyboardEvent) => { if(document.activeElement!==viewer.canvas)return; if(event.key === "Escape"){cancelDrag();penCancel();} if (event.target instanceof HTMLElement && event.target.closest("input,textarea,select")) return; if (event.key === "Enter") finish(); if (event.key === "Backspace" && !editing && !penDrag) { event.preventDefault(); useProjectStore.getState().popDrawVertex(); } };
    window.addEventListener("keydown", keyboard);
    window.addEventListener("geoai:finish-drawing", finish);
    const removeHandles = viewer.scene.postRender.addEventListener(() => {
      viewer.canvas.dataset.boundaryHandles = JSON.stringify(points.map(windowPoint).map(p => p ? { x:p.x,y:p.y } : null));
    });
    const unsubscribe = useProjectStore.subscribe((state, previous) => {
      if (state.activeTool !== drawingTool) return;
      const verticesChanged = state.drawVertices !== previous.drawVertices && state.drawVertices !== points;
      if (verticesChanged) {
        points = state.drawVertices;
        if (guideAnchor && !points.includes(guideAnchor)) guideAnchor = points.at(-1);
        for (const anchor of tangents.keys()) if (!points.includes(anchor)) tangents.delete(anchor);
        redraw();
      }
    });
    useProjectStore.setState({ drawingReadyFor: drawingTool });
    return () => {
      if (useProjectStore.getState().drawingReadyFor === drawingTool) useProjectStore.setState({ drawingReadyFor: null });
      releaseDrag();
      if (pen) {
        endPenDrag(false);
        viewer.canvas.removeEventListener("pointerdown", penDown, true);
        viewer.canvas.removeEventListener("pointermove", penMove, true);
        viewer.canvas.removeEventListener("pointerup", penUp, true);
        viewer.canvas.removeEventListener("pointercancel", penCancel);
        viewer.canvas.removeEventListener("lostpointercapture", penCancel);
        viewer.canvas.removeEventListener("pointerleave", penLeave);
        window.removeEventListener("blur", penCancel);
      }
      viewer.canvas.removeEventListener("pointercancel",cancelDrag); window.removeEventListener("pointerup", releaseDrag); window.removeEventListener("blur", cancelDrag); removeHandles(); if (!viewer.isDestroyed()) { delete viewer.canvas.dataset.boundaryHandles; delete viewer.canvas.dataset.boundaryCloseReady; delete viewer.canvas.dataset.siteHandle; } unsubscribe(); window.removeEventListener("keydown", keyboard); window.removeEventListener("geoai:finish-drawing", finish); destroyInputHandler(handler); if (!viewer.isDestroyed()) { viewer.dataSources.remove(source, true); }
    };
  }, [loaded, drawingTool]);

  // Pick + measure
  useEffect(() => {
    const viewer = viewerRef.current;
    const Cesium = cesiumRef.current;
    if (!viewer || !Cesium || !loaded) return;

    destroyInputHandler(handlerRef.current);
    handlerRef.current = null;

    const handler = new Cesium.ScreenSpaceEventHandler(viewer.scene.canvas);
    let baseComponentsById: Map<string, EditableModelComponent> | null = null;
    let baseComponentsDoc: EditableModelDocument | null = null;
    const getBaseComponentsById = () => {
      const doc = sandboxRenderedDocRef.current ?? editableModel ?? null;
      if (!baseComponentsById || baseComponentsDoc !== doc) {
        baseComponentsDoc = doc;
        baseComponentsById = new Map<string, EditableModelComponent>();
        for (const c of doc?.components ?? []) {
          baseComponentsById.set(c.id, c);
        }
      }
      return baseComponentsById;
    };
    const resolveSelectionMeta = (payload: CesiumPickPayload) => {
      const base = getBaseComponentsById().get(payload.editableComponentId);
      if (base) return base;
      const doc = sandboxRenderedDocRef.current ?? editableModel;
      const typeDef = payload.typeId ? doc?.type_definitions?.[payload.typeId] : undefined;
      const override = doc?.overrides?.[payload.occurrenceId];
      if (!typeDef && !override) return undefined;
      return {
        id: payload.editableComponentId,
        name: typeDef?.name ?? payload.editableComponentId,
        category: typeDef?.category ?? "column",
        layer_group: typeDef?.layer_group,
        material_family: typeDef?.material_family,
        structural_tier: typeDef?.structural_tier,
        visible: override?.visible !== false,
        locked: Boolean(override?.locked),
        occurrence_id: payload.occurrenceId,
        pattern_id: payload.patternId ?? undefined,
        type_id: payload.typeId ?? undefined,
        zone_id: payload.zoneId ?? undefined,
        assembly_id: payload.assemblyId ?? undefined,
        host_component_id: payload.hostComponentId ?? undefined,
      };
    };
    const isVisibleEditable = (componentId: string, storeState = useProjectStore.getState()) => {
      if (Object.prototype.hasOwnProperty.call(storeState.componentVisibilityOverrides, componentId)) {
        return Boolean(storeState.componentVisibilityOverrides[componentId]);
      }
      if (storeState.hiddenComponentIds.includes(componentId)) {
        return false;
      }
      const c = getBaseComponentsById().get(componentId);
      if (c) {
        return c.visible !== false && isComponentVisibleInUnifiedLayers(c, storeState.scene3dLayers);
      }
      const doc = sandboxRenderedDocRef.current ?? editableModel;
      if (doc?.overrides?.[componentId]?.visible === false) {
        return false;
      }
      return Boolean(sandboxPickIndexRef.current);
    };
    const pickSelection = (position: {x:number;y:number}, allowGpuPick = true) => {
      const storeState = useProjectStore.getState();
      const hasSectionCut =
        Boolean(storeState.sectionClipLine?.active) ||
        (storeState.namedSectionPlanes?.some((s) => s.active) ?? false) ||
        effectiveClipRef.current.mode !== "off";
      const canUseCpuPick =
        Boolean(sandboxPickIndexRef.current) &&
        !hasSectionCut &&
        !analysisOverlayActive.current &&
        (!editor?.tool || editor.tool === "select" || selectedComponentIdsRef.current.length === 0);
      if (canUseCpuPick && sandboxPickIndexRef.current) {
        const ray = viewer.camera.getPickRay(new Cesium.Cartesian2(position.x, position.y));
        const cpuHit = ray
          ? pickSandboxRay(
              Cesium,
              ray,
              sandboxPickIndexRef.current,
              (componentId) => isVisibleEditable(componentId, storeState),
            )
          : null;
        if (cpuHit) {
          return { id: cpuHit.payload, primitive: cpuHit.primitive };
        }
        if (!allowGpuPick || sandboxPickIndexRef.current.count > 500) return undefined;
      }
      if (!allowGpuPick) return undefined;
      const first = viewer.scene.pick(position);
      if (!first) return undefined;
      if (String(first?.id?.id ?? "").startsWith("transform:")) return first;
      const now = Cesium.JulianDate.now();
      const firstPayload = extractCesiumPickPayload(first?.id, now, pickMetadataRef.current);
      if (firstPayload) {
        if (isVisibleEditable(firstPayload.editableComponentId, storeState)) return first;
      }
      const visibleEditableHit = viewer.scene.drillPick(position, 8).find((hit: { id?: unknown }) => {
        const payload = extractCesiumPickPayload(hit.id, now, pickMetadataRef.current);
        return payload ? isVisibleEditable(payload.editableComponentId, storeState) : false;
      });
      if (visibleEditableHit) return visibleEditableHit;
      return firstPayload ? undefined : first;
    };
    const handleSelection = (click: { position: { x: number; y: number } }) => {
      if(scene3dMeasureTool==='none' && foundationMarkersRef.current.length > 0){
        const label=foundationMarkersRef.current.find(marker=>{
          const point=Cesium.SceneTransforms.worldToWindowCoordinates(viewer.scene,marker.position);if(marker.box)return click.position.x>=marker.box.x&&click.position.x<=marker.box.x+marker.box.width&&click.position.y>=marker.box.y&&click.position.y<=marker.box.y+marker.box.height;if(!point)return false;
          const lines=marker.name.split('\n'),halfWidth=Math.max(...lines.map(line=>line.length))*3.4+8,halfHeight=lines.length*6.5+5;
          return Math.abs(click.position.x-point.x-12)<=halfWidth&&Math.abs(click.position.y-point.y-14)<=halfHeight;
        });
        if(label?.key){viewer.canvas.setAttribute('data-foundation-last-inspected',String(label.key));window.dispatchEvent(new CustomEvent('geoai:foundation-inspect',{detail:{key:String(label.key)}}));return;}
      }

      const hit = scene3dMeasureTool !== "none" ? viewer.scene.pick(click.position, 1, 1) : pickSelection(click.position);
      if (
        scene3dMeasureTool === "none" &&
        (foundationInspectionRef.current ||
          analysisOverlayActive.current ||
          (dataSourcesRef.current.get("elastic-results")?.entities.values.length ?? 0) > 0)
      ) {
        const hitProps = hit?.id?.properties?.getValue?.(viewer.clock.currentTime) as
          | { foundationCheckKey?: string }
          | undefined;
        const check =
          hitProps?.foundationCheckKey ??
          (hit
            ? viewer.scene
                .drillPick(click.position, 12)
                .map((h: { id?: import("cesium").Entity }) =>
                  h.id?.properties?.getValue?.(viewer.clock.currentTime),
                )
                .filter(Boolean)
                .sort(
                  (
                    a: { engineeringPickPriority?: number },
                    b: { engineeringPickPriority?: number },
                  ) => (b.engineeringPickPriority ?? 0) - (a.engineeringPickPriority ?? 0),
                )
                .map((p: { foundationCheckKey?: string }) => p.foundationCheckKey)
                .find(Boolean)
            : undefined);
        if (check) {
          viewer.canvas.setAttribute("data-foundation-last-inspected", String(check));
          window.dispatchEvent(
            new CustomEvent("geoai:foundation-inspect", { detail: { key: String(check) } }),
          );
          return;
        }
      }
      const isMeasurementMark = (item: typeof hit) => typeof item?.id?.id === "string" && item.id.id.startsWith("measurement-");
      const picked = isMeasurementMark(hit) ? viewer.scene.drillPick(click.position, 8, 1, 1).find((item: typeof hit) => !isMeasurementMark(item)) : hit;
      if (String(picked?.id?.id ?? "").startsWith("transform:")) return;
      const store = useProjectStore.getState();
      if (store.activeTool.startsWith("draw-") || store.activeTool.startsWith("edit-") || store.pendingSave && scene3dMeasureTool === "none") return;

      if (scene3dMeasureTool !== "none") {
        if (measurementFinished.current) return;
        const measurementSequence = measurementRequest.current;
        const props = picked?.id?.properties?.getValue?.(Cesium.JulianDate.now()) ?? {};
        const design = !!props.editableComponentId;
        const ray = viewer.camera.getPickRay(click.position);
        let depthPoint: import("cesium").Cartesian3 | undefined;
        if (picked && viewer.scene.pickPositionSupported) {
          const previous = viewer.scene.pickTranslucentDepth;
          try {
            viewer.scene.pickTranslucentDepth = true;
            depthPoint = viewer.scene.pickPosition(click.position);
          } catch { /* Report an unresolved surface hit below. */ }
          finally { viewer.scene.pickTranslucentDepth = previous; }
        }
        const groundPoint = !picked && ray ? viewer.scene.globe.pick(ray, viewer.scene) : undefined;
        const point = picked ? depthPoint : groundPoint ?? viewer.camera.pickEllipsoid(click.position, Cesium.Ellipsoid.WGS84);
        if (!point) {
          store.setScene3dMeasureReadout({ points: [...measurementSamples.current], status: "error", message: "Surface could not be resolved. Try another point." });
          return;
        }
        const carto = Cesium.Cartographic.fromCartesian(point);
        const longitude = Cesium.Math.toDegrees(carto.longitude), latitude = Cesium.Math.toDegrees(carto.latitude);
        const isCurrent = () => measurementSequence === measurementRequest.current && !measurementFinished.current &&
          useProjectStore.getState().scene3dMeasureTool === scene3dMeasureTool && !viewer.isDestroyed();
        measurementQueue.current = measurementQueue.current.then(async () => {
          if (!isCurrent()) return;
          if (!measurementSamples.current.length) {
            for (const entity of [...viewer.entities.values]) {
              if (entity.id.startsWith("measurement-")) viewer.entities.remove(entity);
            }
          }
          const temporaryModel = Boolean(editor?.comparison || editor?.platformPreview || componentPreview);
          const currentModel = design && editableModel && !temporaryModel;
          const designResolved = currentModel && acceptedPlacement?.elevation != null && acceptedPlacement.status === "VALID" &&
            acceptedPlacement.vertical_reference?.type === "ELLIPSOIDAL";
          const terrainHeight = !!groundPoint && !(viewer.terrainProvider instanceof Cesium.EllipsoidTerrainProvider);
          const elevation = design ? (designResolved ? carto.height : null) : depthPoint || terrainHeight ? carto.height : null;
          let sample: MeasurementPoint = {
            longitude, latitude, elevation,
            source: design ? temporaryModel ? "Model preview" : String(picked.id.name ?? "Design geometry") : picked ? "Rendered context surface" : terrainHeight ? "World terrain" : "Map position",
            dataset: null, version: null, horizontalReference: "EPSG:4326",
            verticalReference: elevation == null ? "UNKNOWN" : design && acceptedPlacement?.vertical_reference?.datumName
              ? `ELLIPSOIDAL · ${acceptedPlacement.vertical_reference.datumName}` : "ELLIPSOIDAL",
            status: design ? designResolved ? "DESIGN_GEOMETRY" : "UNRESOLVED_PLACEMENT" : "VISUAL_REFERENCE",
            classification: design ? designResolved ? "ENGINEERING_RESULT" : "UNKNOWN" : "VISUAL_REFERENCE",
          };
          if (currentModel && editableModel) {
            const hasModelLocation = editableModel.origin.lng !== 0 || editableModel.origin.lat !== 0;
            const lng = acceptedPlacement?.longitude ?? (hasModelLocation ? editableModel.origin.lng : centerLng);
            const lat = acceptedPlacement?.latitude ?? (hasModelLocation ? editableModel.origin.lat : centerLat);
            const origin = Cesium.Cartesian3.fromDegrees(lng, lat, localSandbox ? editableModel.origin.elevation_m : displayElevation);
            const frame = Cesium.Transforms.eastNorthUpToFixedFrame(origin);
            const local = Cesium.Matrix4.multiplyByPoint(Cesium.Matrix4.inverseTransformation(frame, new Cesium.Matrix4()), point, new Cesium.Cartesian3());
            sample.modelPosition = [local.x, local.y, local.z];
          }
          if (!picked && projectTerrain && projectId) {
            store.setScene3dMeasureReadout({ points: [...measurementSamples.current], status: "sampling" });
            try {
              const result = await api.post<{ status:string; elevation:number|null; terrain_dataset_id:number|null; terrain_version_id:number|null; source:string; vertical_reference:{type?:string;datumName?:string}|null; failure_reason?:string }>(`/api/projects/${projectId}/engineering/ground-samples`,{longitude,latitude});
              const reference = result.vertical_reference;
              const verticalReference = reference?.type
                ? [reference.type, reference.datumName].filter(Boolean).join(" · ") : "UNKNOWN";
              const valid = result.status === "VALID" && result.elevation != null && verticalReference !== "UNKNOWN";
              sample = {...sample, elevation:valid ? result.elevation : null, source:result.source === "NONE" ? "Project survey" : result.source,
                dataset:result.terrain_dataset_id,version:result.terrain_version_id,verticalReference,
                status:valid ? result.status : result.failure_reason ?? result.status, classification:valid ? "SURVEY_DERIVED" : "UNKNOWN"};
            } catch { sample = {...sample,elevation:null,verticalReference:"UNKNOWN",status:"SAMPLING_FAILED",classification:"UNKNOWN",source:"Project survey"}; }
          }
          if (!isCurrent()) return;
          measurementSamples.current.push(sample);
          const marker = Cesium.Color.fromCssColorString("#dbc7ff");
          const ink = Cesium.Color.fromCssColorString("#2b2140");
          const count = measurementSamples.current.length;
          viewer.entities.add({
            id: `measurement-point-${count}`, position: point,
            point: { pixelSize: 11, color: marker, outlineColor: ink, outlineWidth: 2, disableDepthTestDistance: Infinity },
            label: { text: String(count), font: "600 11px sans-serif", pixelOffset: new Cesium.Cartesian2(11, -14),
              fillColor: Cesium.Color.WHITE, showBackground: true, backgroundColor: ink, backgroundPadding: new Cesium.Cartesian2(5, 3), disableDepthTestDistance: Infinity },
          });
          if (count >= 2) {
            const path = Array.from({ length: count }, (_, index) => viewer.entities.getById(`measurement-point-${index + 1}`).position.getValue(viewer.clock.currentTime));
            if (scene3dMeasureTool === "area" && path.length >= 3) path.push(path[0]);
            viewer.entities.removeById("measurement-guide");
            viewer.entities.add({ id: "measurement-guide", polyline: {
              positions: path, width: 3, arcType: Cesium.ArcType.NONE,
              material: new Cesium.PolylineOutlineMaterialProperty({ color: marker, outlineColor: ink, outlineWidth: 1 }),
              depthFailMaterial: new Cesium.PolylineDashMaterialProperty({ color: marker.withAlpha(0.6), dashLength: 14 }),
            } });
          }
          viewer.scene.requestRender();
          const points = [...measurementSamples.current];
          const complete = scene3dMeasureTool === "height" || scene3dMeasureTool !== "area" && points.length >= 2;
          store.setScene3dMeasureReadout({ points, status: complete ? "complete" : "collecting" });
          if (complete) measurementSamples.current = [];
        }).catch(() => {
          if (isCurrent()) store.setScene3dMeasureReadout({ points: [...measurementSamples.current], status: "error", message: "Could not measure this surface. Try another point." });
        });
        return;
      }
      if (!picked?.id && selectedComponentIdsRef.current.length && boundary?.type === "Polygon" && scene3dLayers.construction) {
        // Terrain-clamped context can be absent from the GPU pick buffer at
        // close zoom. Keep object selection when the ground click is in the site.
        const ray = viewer.camera.getPickRay(click.position);
        const ground = ray ? viewer.scene.globe.pick(ray, viewer.scene) : undefined;
        if (ground) {
          const carto = Cesium.Cartographic.fromCartesian(ground);
          const x = Cesium.Math.toDegrees(carto.longitude), y = Cesium.Math.toDegrees(carto.latitude);
          const ring = (boundary.coordinates as number[][][])[0];
          let inside = false;
          for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
            const [xi, yi] = ring[i], [xj, yj] = ring[j];
            if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) inside = !inside;
          }
          if (inside) return;
        }
      }
      if (!picked?.id) {
        viewer.selectedEntity = undefined;
        onSelectComponentRef.current?.(null);
        store.clearSelection();
        store.setSelectedObject3d(null);
        return;
      }

      const pickPayload = extractCesiumPickPayload(picked.id, Cesium.JulianDate.now(), pickMetadataRef.current);
      if (pickPayload) {
        if (!isVisibleEditable(pickPayload.editableComponentId, store)) return;
        const comp = resolveSelectionMeta(pickPayload);
        const targetId = pickPayload.occurrenceId || pickPayload.editableComponentId;
        store.setSelectedObject3d(null);
        store.setSelection({
          selectedIds: [targetId],
          activeInstance: {
            id: pickPayload.editableComponentId,
            occurrenceId: pickPayload.occurrenceId,
            patternId: pickPayload.patternId,
            typeId: pickPayload.typeId,
            zoneId: pickPayload.zoneId,
            assemblyId: pickPayload.assemblyId,
            hostComponentId: pickPayload.hostComponentId,
            locked: Boolean(comp?.locked || store.lockedExceptionIds.includes(pickPayload.occurrenceId)),
          },
          hierarchyPath: buildSelectionHierarchyPath(
            comp ?? {
              id: pickPayload.editableComponentId,
              occurrence_id: pickPayload.occurrenceId,
              zone_id: pickPayload.zoneId ?? undefined,
              assembly_id: pickPayload.assemblyId ?? undefined,
              host_component_id: pickPayload.hostComponentId ?? undefined,
            },
            store.project?.name || "Site",
          ),
          directTargetIds: [targetId],
        });
        onSelectComponentRef.current?.(targetId);
        viewer.selectedEntity = pickPayload.entity;
        return;
      }
      const entity = picked.id;
      const props = entity.properties?.getValue?.(Cesium.JulianDate.now()) ?? {};
      if (selectedComponentIdsRef.current.length) return;
      const layer = (props.layer ?? "buildings") as Scene3DLayerKey;
      store.setSelectedObject3d(
        objectInfoFromFeature(String(entity.id), layer, undefined, {
          name: entity.name ?? String(entity.id),
          type: String(props.objectType ?? layer),
          material: props.material ? String(props.material) : undefined,
          heightM: props.heightM ? Number(props.heightM) : undefined,
          lengthM:
            alignment?.type === "LineString" && entity.id === "alignment-centerline"
              ? lineLengthM(alignment.coordinates as [number, number][])
              : undefined,
          properties: props,
        }),
      );
      viewer.selectedEntity = entity;
    };
    handler.setInputAction(handleSelection, Cesium.ScreenSpaceEventType.LEFT_CLICK);
    sitePickRef.current = handleSelection;

    const additivePick = (click: { position: { x: number; y: number } }) => {
      const store = useProjectStore.getState();
      if (store.activeTool !== "select" || store.pendingSave || scene3dMeasureTool !== "none") return;
      const pickedItem = pickSelection(click.position);
      const pickPayload = extractCesiumPickPayload(pickedItem?.id, Cesium.JulianDate.now(), pickMetadataRef.current);
      if (pickPayload && isVisibleEditable(pickPayload.editableComponentId, store)) {
        const comp = resolveSelectionMeta(pickPayload);
        const targetId = pickPayload.occurrenceId || pickPayload.editableComponentId;
        const nextIds = store.selectedIds.includes(targetId)
          ? store.selectedIds.filter((id) => id !== targetId)
          : [...store.selectedIds, targetId];
        store.setSelectedObject3d(null);
        store.setSelection({
          selectedIds: nextIds,
          activeInstance: {
            id: pickPayload.editableComponentId,
            occurrenceId: pickPayload.occurrenceId,
            patternId: pickPayload.patternId,
            typeId: pickPayload.typeId,
            zoneId: pickPayload.zoneId,
            assemblyId: pickPayload.assemblyId,
            hostComponentId: pickPayload.hostComponentId,
            locked: Boolean(comp?.locked || store.lockedExceptionIds.includes(pickPayload.occurrenceId)),
          },
          hierarchyPath: buildSelectionHierarchyPath(
            comp ?? { id: pickPayload.editableComponentId, occurrence_id: pickPayload.occurrenceId },
            store.project?.name || "Site",
          ),
          directTargetIds: nextIds,
        });
        onSelectComponentRef.current?.(targetId, true);
      }
    };
    handler.setInputAction(additivePick, Cesium.ScreenSpaceEventType.LEFT_CLICK, Cesium.KeyboardEventModifier.SHIFT);
    handler.setInputAction(additivePick, Cesium.ScreenSpaceEventType.LEFT_CLICK, Cesium.KeyboardEventModifier.CTRL);

    let hover: { primitive: import("cesium").Primitive; pickedId: unknown; color: Uint8Array } | null = null;
    const clearHover = () => {
      if (hover && !hover.primitive.isDestroyed()) {
        try { hover.primitive.getGeometryInstanceAttributes(hover.pickedId).color = hover.color; } catch { /* disposed with model rebuild */ }
      }
      hover = null;
    };
    let lastHoveredLabel: string | null = null;
    const setHoveredLabelIfChanged = (next: string | null) => {
      if (next !== lastHoveredLabel) {
        lastHoveredLabel = next;
        setHoveredName(next);
      }
    };
    const hoverCanvas = viewer.canvas;
    const leaveHover = () => {
      clearHover(); setHoveredLabelIfChanged(null); delete hoverCanvas.dataset.componentHover;
      useProjectStore.getState().setMapCursor(null);
      if (!viewer.isDestroyed()) viewer.scene.requestRender();
    };
    const computeCenterMetersPerPixel = (): number | null => {
      const w = viewer.canvas.clientWidth;
      const h = viewer.canvas.clientHeight;
      if (w < 64 || h < 64) return null;
      const cx = w / 2;
      const cy = h / 2;
      const fastEllipsoidOnly = Boolean(sandboxPickIndexRef.current && sandboxPickIndexRef.current.count > 500);
      const r1 = fastEllipsoidOnly ? null : viewer.camera.getPickRay(new Cesium.Cartesian2(cx, cy));
      const r2 = fastEllipsoidOnly ? null : viewer.camera.getPickRay(new Cesium.Cartesian2(cx + 50, cy));
      const p1 = r1
        ? (viewer.scene.globe.pick(r1, viewer.scene) ?? viewer.camera.pickEllipsoid(new Cesium.Cartesian2(cx, cy)))
        : viewer.camera.pickEllipsoid(new Cesium.Cartesian2(cx, cy));
      const p2 = r2
        ? (viewer.scene.globe.pick(r2, viewer.scene) ?? viewer.camera.pickEllipsoid(new Cesium.Cartesian2(cx + 50, cy)))
        : viewer.camera.pickEllipsoid(new Cesium.Cartesian2(cx + 50, cy));
      if (p1 && p2) {
        const d = Cesium.Cartesian3.distance(p1, p2) / 50;
        if (Number.isFinite(d) && d > 0) return d;
      }
      const alt = viewer.camera.positionCartographic?.height;
      if (typeof alt === "number" && Number.isFinite(alt) && alt > 0) {
        return Math.max(0.01, (alt * 2 * Math.tan(Math.PI / 6)) / h);
      }
      return null;
    };
    const updateCameraScale = () => {
      const mpp = computeCenterMetersPerPixel();
      if (mpp === null) return;
      const store = useProjectStore.getState();
      const prev = store.mapCursor;
      const camDistanceM = sandboxBounds.current?.center
        ? Cesium.Cartesian3.distance(viewer.camera.positionWC, sandboxBounds.current.center)
        : viewer.camera.positionCartographic?.height ?? 0;
      if (Number.isFinite(camDistanceM) && camDistanceM >= 0) {
        store.setLodMetrics({
          activeEngine: "cesium",
          activeCameraDistanceM: Number(camDistanceM.toFixed(1)),
        });
      }
      store.setMapCursor({
        lngLat: prev?.lngLat ?? null,
        elevationM: prev?.elevationM ?? null,
        metersPerPixel: mpp,
        zoom: prev?.zoom ?? 0,
        bearing: prev?.bearing ?? 0,
        scaleLabel: prev?.scaleLabel ?? "",
      });
    };
    const removeScaleListener = viewer.camera.changed.addEventListener(updateCameraScale);
    updateCameraScale();
    hoverCanvas.addEventListener("pointerleave", leaveHover);
    let lastCursorSyncMs = 0;
    handler.setInputAction((move: { endPosition: { x: number; y: number } }) => {
      const store = useProjectStore.getState();
      const isLargePickScene = Boolean(sandboxPickIndexRef.current && sandboxPickIndexRef.current.count > 500);
      const nowMs = performance.now();
      if (!isLargePickScene || nowMs - lastCursorSyncMs >= 100) {
        lastCursorSyncMs = nowMs;
        const cartesian = isLargePickScene
          ? viewer.camera.pickEllipsoid(new Cesium.Cartesian2(move.endPosition.x, move.endPosition.y))
          : (() => {
              const ray = viewer.camera.getPickRay(new Cesium.Cartesian2(move.endPosition.x, move.endPosition.y));
              return ray ? viewer.scene.globe.pick(ray, viewer.scene) : undefined;
            })();
        if (cartesian) {
          const carto = Cesium.Cartographic.fromCartesian(cartesian);
          const lng = Cesium.Math.toDegrees(carto.longitude);
          const lat = Cesium.Math.toDegrees(carto.latitude);
          const globeHeight = isLargePickScene ? undefined : viewer.scene.globe.getHeight(carto);
          const elev = typeof globeHeight === "number" && Number.isFinite(globeHeight) ? globeHeight : carto.height;
          const headingDeg = Cesium.Math.toDegrees(viewer.camera.heading);
          const mpp = computeCenterMetersPerPixel();
          const prev = store.mapCursor;
          store.setMapCursor({
            lngLat: [lng, lat],
            elevationM: Number.isFinite(elev) ? elev : null,
            metersPerPixel: mpp ?? prev?.metersPerPixel ?? null,
            zoom: prev?.zoom ?? 0,
            bearing: Number.isFinite(headingDeg) ? headingDeg : 0,
            scaleLabel: prev?.scaleLabel ?? "",
          });
        }
      }
      if (viewer.canvas.dataset.mouseOwner || viewer.canvas.dataset.navigationMode && viewer.canvas.dataset.navigationMode !== "select") {
        clearHover(); setHoveredLabelIfChanged(null); delete hoverCanvas.dataset.componentHover; return;
      }
      if (store.activeTool !== "select" || scene3dMeasureTool !== "none" || editor?.tool !== "select") return;
      const viewport = containerRef.current?.parentElement;
      viewport?.style.setProperty("--workspace-hover-x", `${move.endPosition.x}px`);
      viewport?.style.setProperty("--workspace-hover-y", `${move.endPosition.y}px`);
      const picked = pickSelection(move.endPosition, false);
      const hoverPayload = extractCesiumPickPayload(picked?.id, Cesium.JulianDate.now(), pickMetadataRef.current);
      const id = hoverPayload?.editableComponentId;
      if (hover && hover.pickedId === picked?.id) return;
      const hadHover = Boolean(hover);
      clearHover();
      const hoverStoreState = useProjectStore.getState();
      const candidateComp = hoverPayload ? resolveSelectionMeta(hoverPayload) : undefined;
      const component =
        id && candidateComp && isVisibleEditable(id, hoverStoreState)
          ? candidateComp
          : undefined;
      setHoveredLabelIfChanged(component ? componentDisplayName(component as EditableModelComponent) : null);
      if (component) hoverCanvas.dataset.componentHover = "true";
      else delete hoverCanvas.dataset.componentHover;
      let mutatedAppearance = false;
      if (
        component &&
        picked?.primitive?.getGeometryInstanceAttributes &&
        !(picked.primitive as { _struvoMergedChunk?: boolean })._struvoMergedChunk
      ) {
        try {
          const attrs = picked.primitive.getGeometryInstanceAttributes(picked.id);
          hover = { primitive: picked.primitive, pickedId: picked.id, color: new Uint8Array(attrs.color) };
          const tint = Cesium.Color.fromBytes(hover.color[0], hover.color[1], hover.color[2], hover.color[3]);
          const highlight = Cesium.Color.fromCssColorString("#83e6d8").withAlpha(tint.alpha);
          attrs.color = Cesium.ColorGeometryInstanceAttribute.toValue(Cesium.Color.lerp(tint, highlight, 0.24, new Cesium.Color()));
          mutatedAppearance = true;
        } catch { /* overlays use entity highlighting instead */ }
      }
      if (hadHover || mutatedAppearance) {
        viewer.scene.requestRender();
      }
    }, Cesium.ScreenSpaceEventType.MOUSE_MOVE);
    handlerRef.current = handler;
    return () => {
      baseComponentsById?.clear();
      baseComponentsById = null;
      baseComponentsDoc = null;
      removeScaleListener();
      hoverCanvas.removeEventListener("pointerleave", leaveHover);
      clearHover(); if (!viewer.isDestroyed()) delete hoverCanvas.dataset.componentHover;
      if (handlerRef.current === handler) { handlerRef.current = null; sitePickRef.current = null; }
      // This is a request generation counter, not a captured DOM reference.
      // eslint-disable-next-line react-hooks/exhaustive-deps
      measurementRequest.current++;
      destroyInputHandler(handler);
    };
  }, [loaded, scene3dMeasureTool, alignment, boundary, scene3dLayers.construction, projectTerrain, projectId, terrainEpoch, editableModel, acceptedPlacement, editor?.tool, editor?.comparison, editor?.platformPreview, componentPreview, centerLat, centerLng, displayElevation, localSandbox]);

  useEffect(() => {
    resetMeasurement();
  }, [resetMeasurement, scene3dMeasureTool, terrainEpoch, editableModel, acceptedPlacement, editor?.comparison, editor?.platformPreview, componentPreview, displayElevation]);

  if (error) {
    return (
      <div className="flex h-full w-full flex-col items-center justify-center gap-3 p-6 text-center text-sm">
        <p className="font-semibold">3D view unavailable</p><p>WebGL may be unavailable or disabled. Check browser graphics support; software rendering depends on the browser.</p><p className="text-muted-foreground">{error}</p>
        <button className="rounded border border-border px-4 py-2 text-primary" onClick={() => { setError(""); setLoaded(false); setRuntimeRetry(value => value + 1); }}>Retry 3D view</button>
      </div>
    );
  }
  const finishSnip = (rectBox: { left: number; top: number; width: number; height: number } | null, cb: (url: string) => void) => {
    const viewer = viewerRef.current;
    setSnipState(null);
    if (!viewer || viewer.isDestroyed()) return;
    try {
      viewer.render();
      const src = viewer.canvas;
      const clientRect = src.getBoundingClientRect();
      const scaleX = src.width / Math.max(1, clientRect.width);
      const scaleY = src.height / Math.max(1, clientRect.height);
      const sx = rectBox && rectBox.width > 8 && rectBox.height > 8 ? Math.max(0, Math.round(rectBox.left * scaleX)) : 0;
      const sy = rectBox && rectBox.width > 8 && rectBox.height > 8 ? Math.max(0, Math.round(rectBox.top * scaleY)) : 0;
      const sw = rectBox && rectBox.width > 8 && rectBox.height > 8 ? Math.min(src.width - sx, Math.round(rectBox.width * scaleX)) : src.width;
      const sh = rectBox && rectBox.width > 8 && rectBox.height > 8 ? Math.min(src.height - sy, Math.round(rectBox.height * scaleY)) : src.height;
      const maxDim = 768;
      const ratio = Math.min(1, maxDim / Math.max(sw, sh, 1));
      const out = document.createElement("canvas");
      out.width = Math.max(1, Math.round(sw * ratio));
      out.height = Math.max(1, Math.round(sh * ratio));
      const ctx = out.getContext("2d");
      if (ctx) {
        fillCanvasWhite(ctx, out.width, out.height);
        ctx.drawImage(src, sx, sy, sw, sh, 0, 0, out.width, out.height);
        cb(out.toDataURL("image/jpeg", 0.82));
      }
    } catch { /* Ignore WebGL snip failures */ }
  };
  const graphicsLabel: Record<GraphicsQuality, string> = { auto: "Auto", high: "High quality", balanced: "Balanced", performance: "Performance" };
  const graphicsSlot = containerRef.current?.closest(".workspace-map-viewport")?.querySelector("#workspace-dock-card-slot");
  const graphicsPanel = graphicsMenuOpen ? (
    <section
      {...graphicsPanelProps}
      aria-label="Graphics quality options"
      className={`workspace-viewport-panel workspace-graphics-panel pointer-events-auto w-56 rounded-xl border border-border bg-card p-3 text-foreground shadow-xl ${graphicsSlot ? "" : "absolute top-full right-0 z-[100] mt-2"}`}
    >
      <div className="workspace-viewport-panel-title flex items-center justify-between gap-2 border-b border-border pb-1.5">
        <h2 className="text-xs font-semibold">Graphics quality</h2>
        <button type="button" aria-label="Close graphics settings" onClick={dismissGraphics} className="rounded-lg text-muted-foreground hover:bg-muted hover:text-foreground">
          <X className="size-3.5" aria-hidden="true" />
        </button>
      </div>
      <div role="group" aria-label="Render quality" className="grid gap-0.5">
        {(["auto", "high", "balanced", "performance"] as const).map((quality) => (
          <button
            key={quality}
            type="button"
            aria-pressed={graphicsQuality === quality}
            onClick={() => {
              qualityRef.current = quality;
              setGraphicsQuality(quality);
              dismissGraphics();
            }}
            className="flex min-h-8 w-full items-center justify-between rounded-lg px-2.5 text-left text-xs hover:bg-muted/60 aria-pressed:bg-primary/10 aria-pressed:font-medium aria-pressed:text-primary"
          >
            {graphicsLabel[quality]}
            {graphicsQuality === quality && <span aria-hidden="true">✓</span>}
          </button>
        ))}
      </div>
      <label className="mt-2 flex min-h-8 cursor-pointer items-center justify-between gap-2 border-t border-border px-2.5 pt-2 text-xs has-disabled:cursor-default has-disabled:text-muted-foreground">
        Contact shadows
        <input
          type="checkbox"
          className="size-3.5 accent-primary"
          checked={ssaoEnabled && graphicsQuality !== "performance"}
          disabled={graphicsQuality === "performance"}
          onChange={(event) => setSsaoEnabled(event.target.checked)}
        />
      </label>
    </section>
  ) : null;
  const graphicsControl = graphicsEditor && loaded ? (
    <div className={dockRightContainer ? "flex shrink-0 items-center text-xs" : "pointer-events-auto flex shrink-0 items-center text-xs"}>
      <div className="relative">
        <button
          type="button"
          aria-label="Graphics quality"
          {...graphicsTriggerProps}
          onClick={toggleGraphics}
          className={dockRightContainer
            ? "flex h-7 cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg border border-border bg-[#f8fafc] px-2.5 text-[11px] font-medium text-foreground-secondary transition-colors hover:bg-white hover:text-foreground dark:hover:bg-[#2E3137] dark:bg-[#18191C]"
            : "flex h-7 cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg border border-border bg-white/95 px-2.5 text-[11px] font-medium text-foreground shadow-md backdrop-blur-md hover:bg-white dark:bg-[#25272B]/95 dark:hover:bg-[#2E3137]"}
        >
          <span className="font-normal text-muted-foreground">Graphics:</span>
          <span>{graphicsLabel[graphicsQuality]}</span>
          <span className="text-[10px] opacity-60">▾</span>
        </button>
        {graphicsPanel && (graphicsSlot ? createPortal(graphicsPanel, graphicsSlot) : graphicsPanel)}
      </div>
    </div>
  ) : null;
  return <>
    {editor && <SupervisedPrimitiveControls editor={editor} />}
    {graphicsControl && dockRightContainer ? createPortal(graphicsControl, dockRightContainer) : null}
    {!dockRightContainer && loaded && (
      <div
        className={`workspace-graphics-float pointer-events-none absolute top-3 z-30 flex items-center gap-1.5 text-xs ${localSandbox ? "right-12" : "right-3"}`}
      >
        <SectionXrayPopover
          boundsX={editableModel ? editableBounds.x : [-20, 20]}
          boundsZ={editableModel ? editableBounds.z : [-20, 20]}
          onPreviewClipChange={setPreviewClip}
          inline
        />
        {graphicsControl}
      </div>
    )}
    <div className="workspace-viewport-notices pointer-events-none absolute z-40 flex flex-col items-end gap-2">
      {graphicsEditor && graphicsContext !== "ready" && <div role="status">
        <span>{graphicsContext === "lost" ? "Graphics context lost. Waiting for browser recovery." : "Restoring the 3D view…"}</span>
        <button type="button" onClick={() => { setLoaded(false); setRuntimeRetry(value => value + 1); }}>Retry graphics</button>
      </div>}
      {editor?.loadError && <div role="alert">
        <span>Saved model could not load. {editor.loadError}</span>
        <button type="button" onClick={editor.retryModelLoad}>Retry saved model</button>
      </div>}
      {(!loaded || editor?.loading) && !editor?.loadError && <p role="status">Loading the 3D workspace…</p>}
      {loaded && cameraOutside && !elasticResults && drawingTool === "select" && scene3dMeasureTool === "none" && <div role="status">
        <span>Model is outside the current view.</span>
        <button type="button" onClick={() => fitProject("all")}>Fit saved model</button>
      </div>}
      {loaded && editableModel?.components.length && !editableModel.components.some(component => isComponentDisplayVisible(component, componentVisibilityOverrides, hiddenComponentIds))
        ? <p role="status">All model components are hidden. Restore visibility in Layers.</p> : null}
      {loaded && elasticResults && (elasticResults.hideModel || analysisFocusKey) && <div role="status">
        <span>Showing isolated analysis results.</span>
        <button type="button" onClick={() => { setElasticResults(null); window.dispatchEvent(new Event("geoai:guided-restore-model")); fitProject(); }}>Restore full model</button>
      </div>}
    </div>
    {hoveredName && drawingTool === "select" && scene3dMeasureTool === "none" && editor?.tool === "select" && <p className="workspace-viewport-readout workspace-hover-label pointer-events-none absolute z-30 truncate px-3 py-2 text-xs font-medium">{hoveredName}</p>}
    {snipState && (
      <div
        role="application"
        aria-label="Viewport snipping overlay"
        className="absolute inset-0 z-[110] cursor-crosshair bg-foreground/10 select-none"
        onPointerDown={e => {
          const r = e.currentTarget.getBoundingClientRect();
          const pt = { x: e.clientX - r.left, y: e.clientY - r.top };
          e.currentTarget.setPointerCapture(e.pointerId);
          setSnipState(s => s ? { ...s, start: pt, current: pt } : null);
        }}
        onPointerMove={e => {
          if (!snipState.start) return;
          const r = e.currentTarget.getBoundingClientRect();
          setSnipState(s => s ? { ...s, current: { x: Math.max(0, Math.min(r.width, e.clientX - r.left)), y: Math.max(0, Math.min(r.height, e.clientY - r.top)) } } : null);
        }}
        onPointerUp={() => {
          if (!snipState.start || !snipState.current) { finishSnip(null, snipState.onCapture); return; }
          const left = Math.min(snipState.start.x, snipState.current.x);
          const top = Math.min(snipState.start.y, snipState.current.y);
          const width = Math.abs(snipState.current.x - snipState.start.x);
          const height = Math.abs(snipState.current.y - snipState.start.y);
          finishSnip({ left, top, width, height }, snipState.onCapture);
        }}
      >
        <div className="pointer-events-none absolute top-16 left-1/2 -translate-x-1/2 rounded-full border border-border bg-background/95 px-3.5 py-1.5 text-xs font-medium text-foreground shadow-lg backdrop-blur-md">
          Drag on the 3D viewport to snip · Click for full view · Esc to cancel
        </div>
        {snipState.start && snipState.current && (
          <div
            className="pointer-events-none absolute border-2 border-primary bg-primary/10 shadow-[0_0_0_9999px_rgba(0,0,0,0.35)]"
            style={{
              left: Math.min(snipState.start.x, snipState.current.x),
              top: Math.min(snipState.start.y, snipState.current.y),
              width: Math.abs(snipState.current.x - snipState.start.x),
              height: Math.abs(snipState.current.y - snipState.start.y),
            }}
          />
        )}
      </div>
    )}{editor && loaded && (() => {
      const navSlot = typeof document !== "undefined" ? document.getElementById("workspace-mouse-nav-slot") : null;
      const controls = <WorkspaceMouseControls viewer={viewerRef.current} C={cesiumRef.current} editor={editor} modelView={modelView} underground={undergroundView} entities={() => dataSourcesRef.current.get("editable-model")?.entities.values ?? []} bounds={() => sandboxBounds.current} fit={fitProject} onSitePick={point=>sitePickRef.current?.({position:point})} helpContainer={dockRightContainer} />;
      return navSlot ? createPortal(controls, navSlot) : <div className="pointer-events-none absolute top-3 left-1/2 -translate-x-1/2 z-40 flex items-center">{controls}</div>;
    })()}{loaded && dockRightContainer && (
      <SectionXrayPopover
        boundsX={editableModel ? editableBounds.x : [-20, 20]}
        boundsZ={editableModel ? editableBounds.z : [-20, 20]}
        onPreviewClipChange={setPreviewClip}
      />
    )}{loaded && (() => {
      const fsButton = (
        <button
          type="button"
          aria-label={isFullscreen ? "Exit full screen" : "Full screen"}
          aria-pressed={isFullscreen}
          title={isFullscreen ? "Exit full screen" : "Full screen"}
          onClick={toggleFullscreen}
          className="flex h-7 w-7 items-center justify-center rounded-lg border border-border bg-[#f8fafc] text-[#475569] transition-colors hover:bg-white hover:text-[#0f766e] dark:hover:bg-[#2E3137] dark:bg-[#18191C] dark:text-[#B8C0CC] dark:hover:text-white"
        >
          {isFullscreen ? <Minimize2 className="size-3.5" aria-hidden="true" /> : <Maximize2 className="size-3.5" aria-hidden="true" />}
        </button>
      );
      return dockRightContainer ? createPortal(fsButton, dockRightContainer) : <div className="pointer-events-auto absolute bottom-2.5 right-2.5 z-30">{fsButton}</div>;
    })()}{componentPreview && <p role="status" className="absolute left-28 bottom-20 z-30 rounded-xl border border-sky-400/30 bg-background/95 px-3 py-2 text-xs shadow-md backdrop-blur-md">Edit preview · not applied · use Apply or Cancel in Inspect</p>}{editor?.platformPreview && !editor.platformPreview.proposal && <div role="status" className="absolute left-28 top-16 z-30 max-w-xs rounded-xl border border-primary/30 bg-background/95 px-3 py-2 text-xs shadow-md backdrop-blur-md">{editor.platformPreview.label ?? "Platform preview"} · conceptual / unverified <button className="ml-3 text-primary underline" onClick={()=>editor.setPlatformPreview(null)}>Cancel preview</button></div>}{acceptedPlacement?.status === "REVIEW_REQUIRED" && acceptedPlacement.elevation === null && previewHeight !== null && <p role="status" className="pointer-events-none absolute bottom-12 right-3 z-20 rounded border border-white/10 bg-background/90 px-2 py-1 text-[10px] text-muted-foreground">Context-ground preview · elevation unvalidated</p>}{cadMeshError && <p role="alert" className="absolute left-28 top-16 z-30 max-w-xs rounded-xl border border-destructive/40 bg-background/95 px-3 py-2 text-xs shadow-md backdrop-blur-md">{cadMeshError}</p>}{scene3dMeasureTool !== "none" && measurementReadout && <MeasurementResult readout={measurementReadout} mode={scene3dMeasureTool} unit={measureUnit} onClear={resetMeasurement} onFinish={() => { const points = measurementSamples.current; if (points.length < 3 || measurementAreaError(points)) return; measurementFinished.current = true; useProjectStore.getState().setScene3dMeasureReadout({ points: [...points], status: "complete" }); }} />}{transformReadout && <p role="status" style={transformPointer ? {left:Math.min(transformPointer.x,viewerRef.current?.canvas.clientWidth-330),top:Math.min(transformPointer.y,viewerRef.current?.canvas.clientHeight-60)} : {bottom:64,left:64}} className="workspace-viewport-readout pointer-events-none absolute z-40 max-w-[300px] whitespace-pre-line px-3 py-2 font-mono text-xs">{transformReadout}</p>}{loaded && <SunStudyControls key={placementProjectId ?? "local"} viewer={viewerRef.current} Cesium={cesiumRef.current} longitude={centerLng} latitude={centerLat} projectId={localSandbox ? undefined : placementProjectId} buildingsAvailable={photorealisticTilesOn && buildingStatus === "READY" || scene3dLayers.buildings && buildingFeatures.length > 0} terrainAvailable={terrainReady} modelView={modelView} />}<div ref={containerRef} style={{ position: "absolute", inset: 0 }} />{!localSandbox && editableModel && <EngineeringEvidencePanel key={`${editableModel.project_id}:${effectiveScenarioId ?? editableModel.scenario_id}:${modelRevisionId ?? "unsaved"}`} projectId={editableModel.project_id} revisionId={modelRevisionId} origin={editableModel.origin} onPlacement={setAcceptedPlacement} />}{buildingStatus && photorealisticTilesOn && buildingStatus !== "READY" && <p role="alert" className="absolute left-16 top-24 rounded-xl border border-white/15 bg-background/90 px-3 py-2 text-[10px] text-muted-foreground shadow-lg backdrop-blur-xl">Context buildings unavailable: {buildingStatus === "MISSING_TOKEN" ? "configure world data" : "provider could not load"}</p>}{localSandbox && loaded && layers.terrain && <details className="workspace-terrain-status absolute left-16 top-14 z-20 max-w-[330px] rounded-xl border border-white/15 bg-background/95 text-[10px] shadow-lg"><summary role="status" className="cursor-pointer px-3 py-2 text-muted-foreground">{terrainStatus}</summary><div className="space-y-2 border-t border-white/10 px-3 py-3 text-xs leading-relaxed text-muted-foreground"><p>{terrainDetail}</p><p>Elevation scale: {terrainExaggeration}× · source resolution: not reported</p><button className="text-primary underline" onClick={() => setTerrainRetry((n) => n + 1)}>Reload elevation</button><a href="/settings/api-keys" className="block text-primary underline">World data connection</a></div></details>}{localSandbox && loaded && <p className="pointer-events-none absolute left-3 top-3 rounded-sm border border-white/10 bg-background/90 px-3 py-2 text-[10px] text-muted-foreground">Origin {centerLat.toFixed(6)}, {centerLng.toFixed(6)}{!sandboxHasImagery && " · Loading map imagery…"}</p>}{imageryError && <p role="alert" className="absolute left-3 top-12 rounded-sm border border-amber-400/30 bg-background/95 px-3 py-2 text-xs text-amber-200">{imageryError}</p>}{inspectedIfcElement && realityCapture.enabled && <div role="status" aria-label="IFC Element Inspector" className="pointer-events-auto absolute bottom-16 left-20 z-40 w-64 rounded-xl border border-border bg-white/95 p-3 text-xs shadow-xl backdrop-blur-md dark:bg-[#25272B]/95"><div className="mb-1 flex items-center justify-between"><span className="rounded bg-primary/10 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-primary">{inspectedIfcElement.ifcType}</span><button type="button" onClick={() => setInspectedIfcElement(null)} className="text-[10px] text-muted-foreground hover:text-foreground">Close</button></div><div className="font-semibold text-foreground">{inspectedIfcElement.name}</div><div className="font-mono text-[10px] text-muted-foreground">{inspectedIfcElement.globalId}</div>{Object.keys(inspectedIfcElement.properties).length > 0 && <div className="mt-1.5 space-y-0.5 border-t border-border pt-1.5 text-[10px]">{Object.entries(inspectedIfcElement.properties).slice(0, 5).map(([k, v]) => <div key={k} className="flex justify-between gap-2"><span className="text-muted-foreground">{k}</span><span className="font-mono text-foreground">{String(v)}</span></div>)}</div>}</div>}{spatialHazardsEnabled && <div role="status" aria-label="Spatial Hazard Legend" className="pointer-events-auto absolute bottom-16 right-14 z-30 rounded-xl border border-border bg-white/95 px-3 py-2 text-[10px] shadow-lg backdrop-blur-md space-y-1 dark:bg-[#25272B]/95"><div className="font-semibold text-foreground">Terrain Hazard Zones</div><div className="flex items-center gap-1.5"><span className="inline-block size-2 rounded-full bg-rose-600" /><span>Critical Conflict / Clash</span></div><div className="flex items-center gap-1.5"><span className="inline-block size-2 rounded-full bg-amber-500" /><span>Steep Slope / Clearance</span></div><div className="flex items-center gap-1.5"><span className="inline-block size-2 rounded-full bg-cyan-500" /><span>Catchment / Waterway Buffer</span></div></div>}{inspectedHazard && spatialHazardsEnabled && <div role="status" aria-label="Hazard Zone Callout" className="pointer-events-auto absolute bottom-36 right-14 z-40 w-72 rounded-xl border border-border bg-white/95 p-3 text-xs shadow-xl backdrop-blur-md dark:bg-[#25272B]/95"><div className="mb-1 flex items-center justify-between"><span className="rounded bg-rose-500/15 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-rose-700 dark:text-[#FCA5A5]">{inspectedHazard.rule_or_threshold}</span><button type="button" onClick={() => setInspectedHazard(null)} className="text-[10px] text-muted-foreground hover:text-foreground">Close</button></div><div className="font-semibold text-foreground">{inspectedHazard.title}</div><div className="text-[10px] text-muted-foreground">{inspectedHazard.station_or_area}</div><p className="mt-1.5 border-t border-border pt-1.5 text-[10px] leading-relaxed text-muted-foreground">{inspectedHazard.mitigation}</p></div>}{simMode === "4d" && progressiveBuildStages && progressiveBuildStages.length > 0 && (() => {
      const currentStage = progressiveBuildStages[constructionPhaseIndex] ?? progressiveBuildStages[progressiveBuildStages.length - 1];
      return (
        <div role="status" aria-label="Layer of development progression" className="pointer-events-auto absolute bottom-16 left-20 z-40 w-80 rounded-xl border border-primary/30 bg-white/95 p-3 text-xs shadow-xl backdrop-blur-md dark:bg-[#25272B]/95">
          <div className="flex items-center justify-between gap-2">
            <span className="rounded bg-primary/10 px-1.5 py-0.5 font-mono text-[10px] font-bold text-primary">{currentStage.progress_pct}% · {currentStage.lod_range}</span>
            <div className="flex items-center gap-1">
              <button type="button" onClick={() => startProgressiveLayerBuild()} className="rounded border border-border px-1.5 py-0.5 text-[10px] font-medium hover:bg-muted">Replay</button>
              <button type="button" onClick={() => clearProgressiveBuild()} className="rounded border border-border px-1.5 py-0.5 text-[10px] font-medium hover:bg-muted">Full 100%</button>
            </div>
          </div>
          {progressiveBuildLabel && <div className="mt-1 truncate text-[10px] font-medium text-muted-foreground">{progressiveBuildLabel}</div>}
          <div className="font-semibold text-foreground">{currentStage.title}</div>
          <p className="mt-0.5 text-[10px] text-muted-foreground">{currentStage.engineering_focus}</p>
          <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-muted">
            <div className="h-full bg-primary transition-all duration-500" style={{ width: `${currentStage.progress_pct}%` }} />
          </div>
        </div>
      );
    })()}</>;
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
function computePipeShape(Cesium: any, radius: number) {
  const segments = 12;
  const shape = [];
  for (let i = 0; i < segments; i++) {
    const angle = (i / segments) * Math.PI * 2;
    shape.push(new Cesium.Cartesian2(radius * Math.cos(angle), radius * Math.sin(angle)));
  }
  return shape;
}
















