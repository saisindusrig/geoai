"use client";

import { useEffect, useMemo, useRef, useState, type ComponentRef, type MutableRefObject } from "react";
import * as THREE from "three";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import {
  Edges,
  GizmoHelper,
  GizmoViewcube,
  Grid,
  OrbitControls,
  OrthographicCamera,
  PerspectiveCamera,
  TransformControls,
} from "@react-three/drei";
import { AlertTriangle, Box as BoxIcon, Compass, Eye, EyeOff, Grid3X3, Layers, Lock, X } from "lucide-react";
import { useDeviceDarkMode } from "@/hooks/useDeviceDarkMode";
import type { EditableModelEditor } from "@/hooks/useEditableModelEditor";
import { loadCadMeshes } from "@/lib/cad-mesh";
import {
  namedSectionToThreePlane,
  obliqueClipToThreePlanes,
  obliqueNormalEnu,
  sectionLineToThreePlane,
  type AnalysisClip,
  type NamedSectionPlane,
} from "@/lib/editor-clipping";
import {
  expandOccurrencePatterns,
  isComponentVisibleInUnifiedLayers,
} from "@/lib/editable-model";
import { stageThreeScopeTransform } from "@/lib/cesium-transform";
import {
  loadNativeGeometry,
  releaseNativeGeometry,
  retainNativeGeometry,
} from "@/lib/native-catalog";
import {
  componentRotationOrder,
  disposeGeometryBvh,
  extractInstanceTransforms,
  installBvhRaycast,
  isMicroHardwareOrInstanced,
  partitionComponentsForPooledInstancing,
  resolveComponentBufferGeometry,
  type PooledInstancedBucket,
} from "@/lib/sandbox-geometry";
import type { RenderResolution } from "@/lib/bim-lod-4d";
import type { StudioId } from "@/lib/site-assistant";
import { isValidStudioId, STUDIO_REGISTRY } from "@/lib/studio-registry";
import type { EditableModelComponent, EditableModelDocument } from "@/lib/types";
import type { Staged3DDiffSummary } from "@/stores/slices/draftWorkspaceSlice";
import type { CompareWipeMode } from "@/stores/slices/compareAndRepairSlice";
import { isComponentDisplayVisible, useProjectStore, type ActiveClashFocus } from "@/stores/projectStore";
import { buildSelectionHierarchyPath } from "@/stores/slices/selectionSlice";
import { LOD_TIER_LABEL_BY_RESOLUTION } from "@/stores/slices/viewportLodSlice";
import { readUserPreferences, USER_PREFS_UPDATED_EVENT, type UserPreferences } from "@/lib/user-preferences";
import { cn } from "@/lib/utils";

export type WorkflowStage = "plan" | "design" | "analyze" | "review" | "deliver";

export interface ElementDiffItem {
  element_uid: string;
  name: string;
  owner_studio: string;
  change_type: "added" | "removed" | "modified";
  transform_delta?: Record<string, unknown> | null;
  parameter_deltas?: Record<string, Record<string, unknown>>;
  clash_impact_count?: number;
}

export interface ModelDiffResponse {
  project_id: number;
  studio_id?: StudioId | null;
  from_label: string;
  to_label: string;
  added_count: number;
  removed_count: number;
  modified_count: number;
  items: ElementDiffItem[];
}

export interface PrecisionCadViewportProps {
  projectId?: number;
  editableModel?: EditableModelDocument | null;
  editor?: EditableModelEditor;
  selectedComponentIds?: string[];
  onSelectComponent?: (id: string | null, additive?: boolean) => void;
  activeWorkflowStage?: WorkflowStage;
  activeStudio?: StudioId;
  federatedUnderlayOpacity?: number;
  activeModelDiff?: ModelDiffResponse | null;
  isDraftPreviewActive?: boolean;
  staged3dDiff?: Staged3DDiffSummary | null;
  compareActive?: boolean;
  compareMode?: CompareWipeMode;
  compareSplitRatio?: number;
  onTransformSyncTo2D?: (changes: Array<{ id: string; transform: EditableModelComponent["transform"] }>) => void;
  onTransformCommitted?: (changes: Array<{ id: string; transform: EditableModelComponent["transform"] }>) => void;
}

const MEPF_SYSTEM_COLORS: Record<string, string> = {
  supply: "#0284c7",
  return: "#0891b2",
  exhaust: "#64748b",
  chw: "#4f46e5",
  domestic: "#0ea5e9",
  sanitary: "#b45309",
  fire: "#dc2626",
  power: "#ea580c",
};

function dcrColor(utilization: number): string {
  if (!Number.isFinite(utilization)) return "#94a3b8";
  if (utilization <= 0.65) return "#10b981";
  if (utilization <= 0.85) return "#f59e0b";
  if (utilization <= 1.0) return "#f97316";
  return "#ef4444";
}

function resolveMepfColor(component: EditableModelComponent): string {
  const hay = `${component.name} ${component.category} ${component.layer_group ?? ""} ${
    String(component.metadata?.system ?? "")
  }`.toLowerCase();
  for (const [sys, color] of Object.entries(MEPF_SYSTEM_COLORS)) {
    if (hay.includes(sys)) return color;
  }
  return component.material?.color || "#0284c7";
}

export function resolveExplicitComponentOwnerStudio(component: EditableModelComponent): StudioId | null {
  const meta = component.metadata as
    | {
        owner_studio?: unknown;
        ownership?: { owner_studio?: unknown };
      }
    | undefined;
  const direct = meta?.ownership?.owner_studio ?? meta?.owner_studio;
  if (isValidStudioId(direct)) return direct;
  const universalStudio = (component.universal?.identity as { studio_id?: unknown } | undefined)?.studio_id;
  if (isValidStudioId(universalStudio)) return universalStudio;
  return null;
}

export function inferComponentOwnerStudio(component: EditableModelComponent): StudioId | null {
  const explicit = resolveExplicitComponentOwnerStudio(component);
  if (explicit) return explicit;
  const cid = String(component.universal?.identity?.catalog_id ?? "").toLowerCase();
  if (cid.startsWith("arch_")) return "architecture";
  if (cid.startsWith("str_") || cid.startsWith("hw.") || cid.startsWith("det.")) return "structural";
  if (cid.startsWith("mep_")) return "mepf";
  if (cid.startsWith("geo.") || cid.startsWith("tr.") || cid.startsWith("civil")) return "civil";
  const layer = String(component.layer_group ?? "").toLowerCase();
  if (layer.includes("mep") || layer.includes("duct") || layer.includes("pipe")) return "mepf";
  if (layer.includes("road") || layer.includes("bridge") || layer.includes("drainage")) return "civil";
  return null;
}

export function isComponentReadOnlyForStudio(
  component: EditableModelComponent,
  activeStudio: StudioId,
  fromFederatedSlice = false,
): { readOnly: boolean; ownerStudio: StudioId | null } {
  const explicit = resolveExplicitComponentOwnerStudio(component);
  if (explicit) {
    return { readOnly: explicit !== activeStudio, ownerStudio: explicit };
  }
  if (fromFederatedSlice) {
    const inferred = inferComponentOwnerStudio(component);
    if (inferred !== activeStudio) {
      return { readOnly: true, ownerStudio: inferred };
    }
  }
  return { readOnly: false, ownerStudio: activeStudio };
}

export function snapTransformValue(
  value: number,
  step: number,
  precision = 3,
): number {
  if (!Number.isFinite(value)) return 0;
  const snapped = step > 0 ? Math.round(value / step) * step : value;
  return Number(snapped.toFixed(precision));
}

function getComponentElementUid(component: EditableModelComponent): string {
  const uid = (component.metadata as { element_uid?: unknown } | undefined)?.element_uid;
  return typeof uid === "string" && uid.length > 0 ? uid : component.id;
}

function resolveComponentRenderSpec(
  component: EditableModelComponent,
  nativeReadyTick: number,
  cadReadyTick: number,
  detail: "detailed" | "simplified" = "detailed",
): {
  geometry: THREE.BufferGeometry;
  localTransform?: THREE.Matrix4;
  geometryIncludesScale: boolean;
} {
  void nativeReadyTick;
  void cadReadyTick;
  try {
    const resolved = resolveComponentBufferGeometry(component, detail);
    if (resolved) {
      return {
        geometry: resolved.bufferGeometry,
        localTransform: resolved.localTransform,
        geometryIncludesScale: Boolean(resolved.geometryIncludesScale),
      };
    }
  } catch {
    /* fallback to primitive box geometry */
  }
  const g = component.geometry;
  if (g.kind === "box" || g.kind === "extrusion") {
    const [sx, sy, sz] = g.size;
    return {
      geometry: new THREE.BoxGeometry(Math.max(0.02, sx), Math.max(0.02, sy), Math.max(0.02, sz)),
      geometryIncludesScale: false,
    };
  }
  return {
    geometry: new THREE.BoxGeometry(0.5, 0.5, 0.5),
    geometryIncludesScale: false,
  };
}

export function resolvePooledInstancePick(
  occurrenceIds: readonly string[],
  instanceId: number | undefined,
): string | null {
  if (typeof instanceId !== "number" || !Number.isInteger(instanceId)) return null;
  if (instanceId < 0 || instanceId >= occurrenceIds.length) return null;
  return occurrenceIds[instanceId] ?? null;
}

export function createLodGroupForResolution(
  detailedObject: THREE.Object3D,
  simplifiedObject: THREE.Object3D,
  resolution: RenderResolution,
): THREE.LOD {
  const lod = new THREE.LOD();
  if (resolution === "simplified") {
    lod.addLevel(simplifiedObject, 0);
  } else if (resolution === "standard") {
    lod.addLevel(detailedObject, 0);
    lod.addLevel(simplifiedObject, 45);
  } else {
    lod.addLevel(detailedObject, 0);
    lod.addLevel(simplifiedObject, 140);
  }
  return lod;
}

function isEnvelopeCladdingComponent(component: EditableModelComponent): boolean {
  const layer = String(component.layer_group ?? "").toLowerCase();
  const cat = String(component.category ?? "").toLowerCase();
  const role = String(component.universal?.construction?.assembly_role ?? "").toLowerCase();
  const cid = String(component.universal?.identity?.catalog_id ?? "").toLowerCase();
  return (
    layer === "cladding" ||
    layer === "roofing" ||
    layer === "drainage" ||
    cat === "cladding" ||
    cat === "roofing" ||
    cat === "downpipe" ||
    role === "roof_cladding" ||
    role === "wall_cladding" ||
    role === "downpipe" ||
    role === "eave_gutter" ||
    cid.startsWith("arch_cladding") ||
    cid.startsWith("arch_roofing")
  );
}

function isSteelConnectionComponent(component: EditableModelComponent): boolean {
  const cat = String(component.category ?? "").toLowerCase();
  const layer = String(component.layer_group ?? "").toLowerCase();
  const cid = String(component.universal?.identity?.catalog_id ?? "").toLowerCase();
  return (
    cid.startsWith("str_conn_") ||
    cid.startsWith("hw.bolt.") ||
    layer === "gusset_plates" ||
    layer === "base_plates" ||
    layer === "bolts_fasteners" ||
    cat === "gusset_plate" ||
    cat === "stiffener" ||
    cat === "base_plates" ||
    cat === "bolts_fasteners" ||
    cat === "steel_connection"
  );
}

interface ComponentMeshItemProps {
  component: EditableModelComponent;
  selected: boolean;
  nativeReadyTick: number;
  cadReadyTick: number;
  renderResolution?: RenderResolution;
  color: string;
  wireframe: boolean;
  opacity: number;
  showEdges: boolean;
  edgeColor?: string;
  deviceDarkMode?: boolean;
  roughness: number;
  metalness: number;
  modalActive: boolean;
  modalScale: number;
  clippingPlanes: THREE.Plane[];
  draggingElementIdRef: MutableRefObject<string | null>;
  onSelect: (id: string, additive: boolean) => void;
  registerRef: (id: string, group: THREE.Group | null, geometryIncludesScale: boolean) => void;
}

function ComponentMeshItem({
  component,
  selected,
  nativeReadyTick,
  cadReadyTick,
  renderResolution = "detailed",
  color,
  wireframe,
  opacity,
  showEdges,
  edgeColor,
  deviceDarkMode = false,
  roughness,
  metalness,
  modalActive,
  modalScale,
  clippingPlanes,
  draggingElementIdRef,
  onSelect,
  registerRef,
}: ComponentMeshItemProps) {
  const groupRef = useRef<THREE.Group | null>(null);
  const instancedRef = useRef<THREE.InstancedMesh | null>(null);
  const meshRef = useRef<THREE.Mesh | null>(null);

  const enuPos = useMemo<[number, number, number]>(() => {
    const [x, y, z] = component.transform.position;
    return [x, y, z];
  }, [component.transform.position]);

  const rotationOrder = useMemo(
    () => componentRotationOrder(component),
    [component],
  );

  const enuRot = useMemo<[number, number, number, THREE.EulerOrder]>(() => {
    const [rx, ry, rz] = component.transform.rotation_deg;
    return [
      THREE.MathUtils.degToRad(rx),
      THREE.MathUtils.degToRad(ry),
      THREE.MathUtils.degToRad(rz),
      rotationOrder,
    ];
  }, [component.transform.rotation_deg, rotationOrder]);

  const detailTier = renderResolution === "simplified" ? "simplified" : "detailed";
  const renderSpec = useMemo(
    () => resolveComponentRenderSpec(component, nativeReadyTick, cadReadyTick, detailTier),
    [component, nativeReadyTick, cadReadyTick, detailTier],
  );

  const instanceMatrices = useMemo(
    () => extractInstanceTransforms(component),
    [component],
  );

  const omitEdges = useMemo(
    () =>
      isMicroHardwareOrInstanced(component, instanceMatrices.length || 1) ||
      Boolean(component.metadata?.batched_segments),
    [component, instanceMatrices.length],
  );

  useEffect(() => {
    const retained = retainNativeGeometry(component, detailTier);
    return () => {
      if (retained) {
        releaseNativeGeometry(component, detailTier);
      }
      if (!renderSpec.geometry.userData?.sharedHardware) {
        disposeGeometryBvh(renderSpec.geometry);
        renderSpec.geometry.dispose();
      }
    };
  }, [component, detailTier, renderSpec.geometry]);

  useEffect(() => {
    if (meshRef.current?.geometry) {
      installBvhRaycast(meshRef.current);
    }
    if (instancedRef.current?.geometry) {
      installBvhRaycast(instancedRef.current);
    }
  }, [renderSpec.geometry]);

  useEffect(() => {
    const inst = instancedRef.current;
    if (!inst || instanceMatrices.length < 2) return;
    for (let i = 0; i < instanceMatrices.length; i++) {
      const m = renderSpec.localTransform
        ? instanceMatrices[i].clone().multiply(renderSpec.localTransform)
        : instanceMatrices[i];
      inst.setMatrixAt(i, m);
    }
    inst.instanceMatrix.needsUpdate = true;
    inst.computeBoundingBox();
    inst.computeBoundingSphere();
  }, [instanceMatrices, renderSpec.localTransform]);

  useFrame(({ clock }) => {
    if (!groupRef.current) return;
    if (draggingElementIdRef.current === component.id) return;
    if (modalActive) {
      const phase = Math.sin(clock.getElapsedTime() * 3.2);
      const heightFactor = Math.max(0, enuPos[2] / 12);
      groupRef.current.position.x = enuPos[0] + phase * 0.25 * modalScale * heightFactor;
      groupRef.current.position.y = enuPos[1] + phase * 0.1 * modalScale * heightFactor;
      groupRef.current.position.z = enuPos[2];
    } else {
      groupRef.current.position.set(enuPos[0], enuPos[1], enuPos[2]);
    }
  });

  const [sx, sy, sz] = renderSpec.geometryIncludesScale ? [1, 1, 1] : component.transform.scale;
  const localMatrixArray = useMemo(
    () => (renderSpec.localTransform && instanceMatrices.length < 2 ? renderSpec.localTransform.elements : null),
    [renderSpec.localTransform, instanceMatrices.length],
  );

  return (
    <group
      ref={(node) => {
        groupRef.current = node;
        registerRef(component.id, node, renderSpec.geometryIncludesScale);
      }}
      position={enuPos}
      rotation={enuRot}
      scale={[sx, sy, sz]}
      onClick={(e) => {
        e.stopPropagation();
        onSelect(component.id, Boolean(e.shiftKey || e.ctrlKey || e.metaKey));
      }}
    >
      {instanceMatrices.length >= 2 ? (
        <instancedMesh
          ref={instancedRef}
          args={[renderSpec.geometry, undefined, instanceMatrices.length]}
          castShadow
          receiveShadow
        >
          <meshStandardMaterial
            color={selected ? (deviceDarkMode ? "#ffffff" : "#0f766e") : color}
            roughness={roughness}
            metalness={metalness}
            wireframe={wireframe}
            transparent={opacity < 0.99}
            opacity={opacity}
            emissive={selected ? (deviceDarkMode ? "#404040" : "#115e59") : "#000000"}
            emissiveIntensity={selected ? 0.35 : 0}
            clippingPlanes={clippingPlanes}
            side={clippingPlanes.length > 0 ? THREE.DoubleSide : THREE.FrontSide}
          />
        </instancedMesh>
      ) : (
        <mesh
          ref={meshRef}
          geometry={renderSpec.geometry}
          matrixAutoUpdate={!localMatrixArray}
          matrix={localMatrixArray ? renderSpec.localTransform : undefined}
          castShadow
          receiveShadow
        >
          <meshStandardMaterial
            color={selected ? (deviceDarkMode ? "#ffffff" : "#0f766e") : color}
            roughness={roughness}
            metalness={metalness}
            wireframe={wireframe}
            transparent={opacity < 0.99}
            opacity={opacity}
            emissive={selected ? (deviceDarkMode ? "#404040" : "#115e59") : "#000000"}
            emissiveIntensity={selected ? 0.35 : 0}
            clippingPlanes={clippingPlanes}
            side={clippingPlanes.length > 0 ? THREE.DoubleSide : THREE.FrontSide}
          />
          {showEdges && !omitEdges && <Edges threshold={18} color={edgeColor ?? (selected ? (deviceDarkMode ? "#ffffff" : "#5eead4") : "#334155")} />}
        </mesh>
      )}
    </group>
  );
}

function PooledInstancedBucketMesh({
  bucket,
  selectedIds,
  nativeReadyTick,
  cadReadyTick,
  renderResolution,
  deviceDarkMode,
  clippingPlanes,
  onSelectOccurrence,
}: {
  bucket: PooledInstancedBucket;
  selectedIds: string[];
  nativeReadyTick: number;
  cadReadyTick: number;
  renderResolution: RenderResolution;
  deviceDarkMode: boolean;
  clippingPlanes: THREE.Plane[];
  onSelectOccurrence: (component: EditableModelComponent, additive: boolean) => void;
}) {
  const lodRef = useRef<THREE.LOD | null>(null);

  const { lodObject, cleanup } = useMemo(() => {
    const detailedSpec = resolveComponentRenderSpec(bucket.prototype, nativeReadyTick, cadReadyTick, "detailed");
    const simplifiedSpec = resolveComponentRenderSpec(bucket.prototype, nativeReadyTick, cadReadyTick, "simplified");
    const baseHex = bucket.prototype.material?.color || "#475569";
    const mat = new THREE.MeshStandardMaterial({
      color: "#ffffff",
      roughness: bucket.prototype.material?.roughness ?? 0.45,
      metalness: bucket.prototype.material?.metalness ?? 0.65,
      clippingPlanes,
      side: clippingPlanes.length > 0 ? THREE.DoubleSide : THREE.FrontSide,
    });

    const buildInst = (spec: ReturnType<typeof resolveComponentRenderSpec>) => {
      const inst = new THREE.InstancedMesh(spec.geometry, mat, bucket.components.length);
      const dummy = new THREE.Object3D();
      const selColor = new THREE.Color(deviceDarkMode ? "#75D4C5" : "#0F766E");
      const baseColor = new THREE.Color(baseHex);
      for (let i = 0; i < bucket.components.length; i += 1) {
        const comp = bucket.components[i];
        dummy.position.fromArray(comp.transform.position);
        dummy.rotation.order = componentRotationOrder(comp);
        dummy.rotation.set(
          ...(comp.transform.rotation_deg.map(THREE.MathUtils.degToRad) as [number, number, number]),
        );
        if (spec.geometryIncludesScale) dummy.scale.setScalar(1);
        else dummy.scale.fromArray(comp.transform.scale);
        dummy.updateMatrix();
        const m = spec.localTransform
          ? dummy.matrix.clone().multiply(spec.localTransform)
          : dummy.matrix;
        inst.setMatrixAt(i, m);
        const occId = comp.occurrence_id ?? comp.id;
        inst.setColorAt(i, selectedIds.includes(occId) || selectedIds.includes(comp.id) ? selColor : baseColor);
      }
      inst.instanceMatrix.needsUpdate = true;
      if (inst.instanceColor) inst.instanceColor.needsUpdate = true;
      inst.computeBoundingBox();
      inst.computeBoundingSphere();
      inst.castShadow = true;
      inst.receiveShadow = true;
      inst.userData.poolKey = bucket.poolKey;
      inst.userData.occurrenceIds = bucket.occurrenceIds;
      installBvhRaycast(inst);
      return inst;
    };

    const detailedMesh = buildInst(detailedSpec);
    const simplifiedMesh =
      simplifiedSpec.geometry === detailedSpec.geometry ? detailedMesh : buildInst(simplifiedSpec);
    const lod = createLodGroupForResolution(detailedMesh, simplifiedMesh, renderResolution);

    return {
      lodObject: lod,
      cleanup: () => {
        detailedMesh.dispose();
        if (simplifiedMesh !== detailedMesh) simplifiedMesh.dispose();
        mat.dispose();
        if (!detailedSpec.geometry.userData?.sharedHardware) {
          disposeGeometryBvh(detailedSpec.geometry);
          detailedSpec.geometry.dispose();
        }
        if (
          simplifiedSpec.geometry !== detailedSpec.geometry &&
          !simplifiedSpec.geometry.userData?.sharedHardware
        ) {
          disposeGeometryBvh(simplifiedSpec.geometry);
          simplifiedSpec.geometry.dispose();
        }
      },
    };
  }, [bucket, selectedIds, nativeReadyTick, cadReadyTick, renderResolution, deviceDarkMode, clippingPlanes]);

  useEffect(() => {
    lodRef.current = lodObject;
    return () => {
      cleanup();
    };
  }, [lodObject, cleanup]);

  useFrame(({ camera }) => {
    lodRef.current?.update(camera);
  });

  return (
    <primitive
      object={lodObject}
      onClick={(e: { stopPropagation: () => void; instanceId?: number; shiftKey?: boolean; ctrlKey?: boolean; metaKey?: boolean }) => {
        e.stopPropagation();
        const occId = resolvePooledInstancePick(bucket.occurrenceIds, e.instanceId);
        if (!occId) return;
        const comp = bucket.components.find((c) => (c.occurrence_id ?? c.id) === occId);
        if (comp) {
          onSelectOccurrence(comp, Boolean(e.shiftKey || e.ctrlKey || e.metaKey));
        }
      }}
    />
  );
}

function LodMetricsReporter({
  orbitTarget,
  instancedDrawCalls,
  instancedElementCount,
  renderResolution,
}: {
  orbitTarget: [number, number, number];
  instancedDrawCalls: number;
  instancedElementCount: number;
  renderResolution: RenderResolution;
}) {
  const lastReportedRef = useRef<{ dist: number; draws: number; count: number; res: RenderResolution } | null>(null);
  const targetVec = useMemo(() => new THREE.Vector3(...orbitTarget), [orbitTarget]);

  useFrame(({ camera }) => {
    const dist = Math.round(camera.position.distanceTo(targetVec) * 10) / 10;
    const prev = lastReportedRef.current;
    if (
      prev &&
      Math.abs(prev.dist - dist) < 0.5 &&
      prev.draws === instancedDrawCalls &&
      prev.count === instancedElementCount &&
      prev.res === renderResolution
    ) {
      return;
    }
    lastReportedRef.current = {
      dist,
      draws: instancedDrawCalls,
      count: instancedElementCount,
      res: renderResolution,
    };
    useProjectStore.getState().setLodMetrics({
      activeEngine: "three",
      activeCameraDistanceM: dist,
      instancedDrawCalls,
      instancedElementCount,
      lodTierLabel: LOD_TIER_LABEL_BY_RESOLUTION[renderResolution],
    });
  });

  return null;
}

function ClashFocusMarker({ focus }: { focus: ActiveClashFocus }) {
  const ringRef = useRef<THREE.Mesh | null>(null);

  useFrame(({ clock }) => {
    if (!ringRef.current) return;
    const pulse = 1 + 0.22 * Math.sin(clock.getElapsedTime() * 4.5);
    ringRef.current.scale.setScalar(pulse);
  });

  return (
    <group position={focus.centroid}>
      <mesh ref={ringRef}>
        <sphereGeometry args={[0.65, 20, 20]} />
        <meshBasicMaterial color="#ef4444" wireframe transparent opacity={0.8} />
      </mesh>
      <mesh>
        <sphereGeometry args={[0.28, 16, 16]} />
        <meshStandardMaterial color="#f59e0b" emissive="#ef4444" emissiveIntensity={0.6} transparent opacity={0.9} />
      </mesh>
    </group>
  );
}

function ClashFocusCameraController({
  focus,
  orbitRef,
}: {
  focus: ActiveClashFocus | null;
  orbitRef: MutableRefObject<ComponentRef<typeof OrbitControls> | null>;
}) {
  const activeGoalRef = useRef<THREE.Vector3 | null>(null);
  const lastIssueIdRef = useRef<number | null>(null);

  useEffect(() => {
    if (!focus) {
      activeGoalRef.current = null;
      lastIssueIdRef.current = null;
      return;
    }
    // ENU (x, y, z) -> Three.js (x, z, -y) matching <group rotation={[-Math.PI / 2, 0, 0]}>
    activeGoalRef.current = new THREE.Vector3(
      focus.centroid[0],
      focus.centroid[2],
      -focus.centroid[1],
    );
    lastIssueIdRef.current = focus.issueId;
  }, [focus]);

  useFrame(() => {
    if (!activeGoalRef.current || !orbitRef.current) return;
    const target = orbitRef.current.target;
    target.lerp(activeGoalRef.current, 0.14);
    orbitRef.current.update();
    if (target.distanceTo(activeGoalRef.current) < 0.05) {
      activeGoalRef.current = null;
    }
  });

  return null;
}

function StructuralOverlayMeshes({
  mode,
  overlays,
  bounds,
}: {
  mode: string;
  overlays: Record<string, unknown>;
  bounds: { minX: number; maxX: number; minY: number; maxY: number; minZ: number; maxZ: number };
}) {
  const diagramSegments = useMemo(() => {
    const rawCurves = (overlays[`${mode}_diagrams`] ?? overlays.frame_diagrams) as
      | Array<{ points?: Array<[number, number, number]>; color?: string }>
      | undefined;
    if (Array.isArray(rawCurves) && rawCurves.length > 0) {
      return rawCurves
        .filter((c) => Array.isArray(c.points) && c.points.length >= 2)
        .map((c, idx) => {
          const pts = c.points!.map(([x, y, z]) => new THREE.Vector3(x, y, z));
          const geom = new THREE.BufferGeometry().setFromPoints(pts);
          return { id: `diag-${idx}`, geom, color: c.color || "#2563eb" };
        });
    }
    if (mode !== "bmd" && mode !== "sfd" && mode !== "axial") return [];
    const span = Math.max(8, bounds.maxX - bounds.minX);
    const midX = (bounds.minX + bounds.maxX) / 2;
    const midY = (bounds.minY + bounds.maxY) / 2;
    const topZ = Math.max(3, bounds.maxZ);
    const pts: THREE.Vector3[] = [];
    const steps = 24;
    for (let i = 0; i <= steps; i++) {
      const t = i / steps;
      const x = midX - span / 2 + span * t;
      const val =
        mode === "bmd"
          ? Math.sin(t * Math.PI) * 2.2
          : mode === "sfd"
            ? (0.5 - t) * 2.4
            : 1.2 * Math.cos(t * Math.PI);
      pts.push(new THREE.Vector3(x, midY, topZ + val));
    }
    return [
      {
        id: `synthetic-${mode}`,
        geom: new THREE.BufferGeometry().setFromPoints(pts),
        color: mode === "bmd" ? "#2563eb" : mode === "sfd" ? "#dc2626" : "#059669",
      },
    ];
  }, [mode, overlays, bounds]);

  useEffect(() => {
    return () => {
      diagramSegments.forEach((s) => s.geom.dispose());
    };
  }, [diagramSegments]);

  if (mode === "shell_contour") {
    const w = Math.max(6, bounds.maxX - bounds.minX);
    const d = Math.max(6, bounds.maxY - bounds.minY);
    const cx = (bounds.minX + bounds.maxX) / 2;
    const cy = (bounds.minY + bounds.maxY) / 2;
    return (
      <mesh position={[cx, cy, 0.25]}>
        <planeGeometry args={[w, d, 12, 12]} />
        <meshBasicMaterial color="#0ea5e9" wireframe transparent opacity={0.55} />
      </mesh>
    );
  }

  return (
    <group>
      {diagramSegments.map((seg) => (
        <line key={seg.id}>
          <primitive object={seg.geom} attach="geometry" />
          <lineBasicMaterial color={seg.color} linewidth={2} />
        </line>
      ))}
    </group>
  );
}

function MepfThermalSlice({
  bounds,
  mode,
}: {
  bounds: { minX: number; maxX: number; minY: number; maxY: number; minZ: number; maxZ: number };
  mode: string;
}) {
  if (mode !== "thermal_cfd" && mode !== "velocity") return null;
  const w = Math.max(8, bounds.maxX - bounds.minX);
  const d = Math.max(8, bounds.maxY - bounds.minY);
  const cx = (bounds.minX + bounds.maxX) / 2;
  const cy = (bounds.minY + bounds.maxY) / 2;
  return (
    <mesh position={[cx, cy, 1.5]}>
      <planeGeometry args={[w, d, 16, 16]} />
      <meshStandardMaterial
        color={mode === "thermal_cfd" ? "#f97316" : "#06b6d4"}
        transparent
        opacity={0.28}
        side={THREE.DoubleSide}
      />
    </mesh>
  );
}

export function computeThreeSplitScissorRects(
  width: number,
  height: number,
  splitRatio: number,
): {
  splitX: number;
  before: [number, number, number, number];
  after: [number, number, number, number];
} {
  const safeW = Math.max(0, Math.round(width));
  const safeH = Math.max(0, Math.round(height));
  const ratio = Number.isFinite(splitRatio) ? Math.min(1, Math.max(0, splitRatio)) : 0.5;
  const splitX = Math.max(0, Math.min(safeW, Math.round(ratio * safeW)));
  return {
    splitX,
    before: [0, 0, splitX, safeH],
    after: [splitX, 0, Math.max(0, safeW - splitX), safeH],
  };
}

function SplitWipeScissorRenderer({
  splitRatio,
  beforeGroupRef,
  afterGroupRef,
}: {
  splitRatio: number;
  beforeGroupRef: MutableRefObject<THREE.Group | null>;
  afterGroupRef: MutableRefObject<THREE.Group | null>;
}) {
  const { gl, size } = useThree();

  useEffect(() => {
    const beforeNode = beforeGroupRef.current;
    const afterNode = afterGroupRef.current;
    return () => {
      gl.setScissorTest(false);
      gl.setViewport(0, 0, size.width, size.height);
      if (beforeNode) beforeNode.visible = true;
      if (afterNode) afterNode.visible = true;
    };
  }, [gl, size.width, size.height, beforeGroupRef, afterGroupRef]);

  useFrame(({ gl: renderer, scene, camera, size: frameSize }) => {
    const rects = computeThreeSplitScissorRects(
      frameSize.width,
      frameSize.height,
      splitRatio,
    );
    const beforeGrp = beforeGroupRef.current;
    const afterGrp = afterGroupRef.current;
    const prevAutoClear = renderer.autoClear;

    renderer.setScissorTest(true);
    renderer.setViewport(0, 0, frameSize.width, frameSize.height);
    renderer.autoClear = true;

    if (beforeGrp) beforeGrp.visible = true;
    if (afterGrp) afterGrp.visible = false;
    renderer.setScissor(...rects.before);
    renderer.render(scene, camera);

    if (beforeGrp) beforeGrp.visible = false;
    if (afterGrp) afterGrp.visible = true;
    renderer.setScissor(...rects.after);
    renderer.render(scene, camera);

    renderer.setScissorTest(false);
    renderer.autoClear = prevAutoClear;
    if (beforeGrp) beforeGrp.visible = true;
    if (afterGrp) afterGrp.visible = true;
  }, 1);

  return null;
}

function SectionPlaneHelperOverlay({
  clip,
  namedSections,
  enuBounds,
  onFlipOblique,
  onFlipNamed,
}: {
  clip: AnalysisClip;
  namedSections: NamedSectionPlane[];
  enuBounds: { minX: number; maxX: number; minY: number; maxY: number; minZ: number; maxZ: number };
  onFlipOblique: () => void;
  onFlipNamed: (id: string) => void;
}) {
  const span = Math.max(
    14,
    enuBounds.maxX - enuBounds.minX,
    enuBounds.maxY - enuBounds.minY,
    enuBounds.maxZ - enuBounds.minZ,
  ) * 1.1;
  const cx = 0.5 * (enuBounds.minX + enuBounds.maxX);
  const cy = 0.5 * (enuBounds.minY + enuBounds.maxY);
  const cz = 0.5 * (enuBounds.minZ + enuBounds.maxZ);

  const items: Array<{
    key: string;
    pos: [number, number, number];
    quat: THREE.Quaternion;
    color: string;
    onClick: () => void;
  }> = [];

  const zAxis = new THREE.Vector3(0, 0, 1);

  if (clip.mode === "oblique" || clip.mode === "horizontal" || clip.mode === "vertical") {
    const dirEnu =
      clip.mode === "horizontal"
        ? new THREE.Vector3(0, 0, 1)
        : clip.mode === "vertical"
          ? new THREE.Vector3(1, 0, 0)
          : obliqueNormalEnu(clip.azimuthDeg ?? 0, clip.pitchDeg ?? 0, false);
    const ptEnu =
      clip.mode === "horizontal"
        ? new THREE.Vector3(cx, cy, clip.value)
        : clip.mode === "vertical"
          ? new THREE.Vector3(clip.value, cy, cz)
          : new THREE.Vector3(cx, cy, cz).addScaledVector(dirEnu, clip.value);
    const normal = clip.flipped ? dirEnu.clone().negate() : dirEnu;
    const quat = new THREE.Quaternion().setFromUnitVectors(zAxis, normal.normalize());
    items.push({
      key: `clip-${clip.mode}`,
      pos: [ptEnu.x, ptEnu.y, ptEnu.z],
      quat,
      color: "#06b6d4",
      onClick: onFlipOblique,
    });
  }

  for (const sec of namedSections) {
    if (!sec.active) continue;
    const sign = sec.flipped ? -1 : 1;
    const normal = new THREE.Vector3(sec.nxEnu * sign, sec.nyEnu * sign, sec.nzEnu * sign);
    if (normal.lengthSq() > 1e-12) normal.normalize();
    else normal.set(1, 0, 0);
    const quat = new THREE.Quaternion().setFromUnitVectors(zAxis, normal);
    items.push({
      key: `named-${sec.id}`,
      pos: [sec.pxEnu, sec.pyEnu, sec.pzEnu],
      quat,
      color: "#14b8a6",
      onClick: () => onFlipNamed(sec.id),
    });
  }

  if (items.length === 0) return null;

  return (
    <group name="section-plane-gizmos">
      {items.map((item) => (
        <group
          key={item.key}
          position={item.pos}
          quaternion={item.quat}
          onClick={(e) => {
            e.stopPropagation();
            item.onClick();
          }}
        >
          <mesh>
            <planeGeometry args={[span, span]} />
            <meshBasicMaterial
              color={item.color}
              transparent
              opacity={0.14}
              depthWrite={false}
              side={THREE.DoubleSide}
            />
            <Edges color={item.color} />
          </mesh>
          <mesh position={[0, 0, 0.9]} rotation={[Math.PI / 2, 0, 0]}>
            <coneGeometry args={[0.28, 0.75, 12]} />
            <meshBasicMaterial color={item.color} />
          </mesh>
        </group>
      ))}
    </group>
  );
}

export default function PrecisionCadViewport({
  projectId,
  editableModel,
  editor,
  selectedComponentIds = [],
  onSelectComponent,
  activeWorkflowStage = "design",
  activeStudio: propActiveStudio,
  federatedUnderlayOpacity = 0.35,
  activeModelDiff = null,
  isDraftPreviewActive: propDraftPreviewActive,
  staged3dDiff: propStaged3dDiff,
  compareActive: propCompareActive,
  compareMode: propCompareMode,
  compareSplitRatio: propCompareSplitRatio,
  onTransformSyncTo2D,
  onTransformCommitted,
}: PrecisionCadViewportProps) {
  const storeActiveStudio = useProjectStore((s) => s.activeStudio);
  const storeDraftPreviewActive = useProjectStore((s) => s.isDraftPreviewActive);
  const storeStaged3dDiff = useProjectStore((s) => s.staged3dDiff);
  const storeCompareActive = useProjectStore((s) => s.compareActive);
  const storeCompareMode = useProjectStore((s) => s.compareMode);
  const storeCompareSplitRatio = useProjectStore((s) => s.compareSplitRatio);
  const isDraftPreviewActive = propDraftPreviewActive ?? storeDraftPreviewActive;
  const staged3dDiff = propStaged3dDiff !== undefined ? propStaged3dDiff : storeStaged3dDiff;
  const compareActive = propCompareActive ?? storeCompareActive;
  const compareMode = propCompareMode ?? storeCompareMode;
  const compareSplitRatio = propCompareSplitRatio ?? storeCompareSplitRatio;
  const activeStudio = propActiveStudio ?? storeActiveStudio;
  const cadProjection = useProjectStore((s) => s.cadProjection);
  const setCadProjection = useProjectStore((s) => s.setCadProjection);
  const showGridlines = useProjectStore((s) => s.showGridlines);
  const setShowGridlines = useProjectStore((s) => s.setShowGridlines);
  const prevGridPrefRef = useRef<boolean | null>(null);
  useEffect(() => {
    const initial = readUserPreferences().showGridHelper;
    prevGridPrefRef.current = initial;
    setShowGridlines(initial);
    const onPrefs = (event: Event) => {
      const next = (event as CustomEvent<UserPreferences>).detail;
      if (typeof next?.showGridHelper === "boolean" && next.showGridHelper !== prevGridPrefRef.current) {
        prevGridPrefRef.current = next.showGridHelper;
        setShowGridlines(next.showGridHelper);
      }
    };
    const onStorage = (event: StorageEvent) => {
      if (event.key !== "struvocivil:user-prefs:v1") return;
      const next = readUserPreferences().showGridHelper;
      if (next !== prevGridPrefRef.current) {
        prevGridPrefRef.current = next;
        setShowGridlines(next);
      }
    };
    window.addEventListener(USER_PREFS_UPDATED_EVENT, onPrefs);
    window.addEventListener("storage", onStorage);
    return () => {
      window.removeEventListener(USER_PREFS_UPDATED_EVENT, onPrefs);
      window.removeEventListener("storage", onStorage);
    };
  }, [setShowGridlines]);
  const showStoreyPlanes = useProjectStore((s) => s.showStoreyPlanes);
  const setShowStoreyPlanes = useProjectStore((s) => s.setShowStoreyPlanes);
  const archRenderMode = useProjectStore((s) => s.archRenderMode);
  const setArchRenderMode = useProjectStore((s) => s.setArchRenderMode);
  const storeySliceIndex = useProjectStore((s) => s.storeySliceIndex);
  const setStoreySliceIndex = useProjectStore((s) => s.setStoreySliceIndex);
  const structuralOverlayMode = useProjectStore((s) => s.structuralOverlayMode);
  const setStructuralOverlayMode = useProjectStore((s) => s.setStructuralOverlayMode);
  const modalShapeScale = useProjectStore((s) => s.modalShapeScale);
  const setModalShapeScale = useProjectStore((s) => s.setModalShapeScale);
  const mepfSystemFilter = useProjectStore((s) => s.mepfSystemFilter);
  const setMepfSystemFilter = useProjectStore((s) => s.setMepfSystemFilter);
  const pipelineGhostBoxes = useProjectStore((s) => s.pipelineGhostBoxes);
  const studioResults = useProjectStore((s) => s.studioResults);
  const componentUtilizations = useProjectStore((s) => s.componentUtilizations);
  const utilizationHeatmapEnabled = useProjectStore((s) => s.utilizationHeatmapEnabled);
  const overrides = useProjectStore((s) => s.componentVisibilityOverrides);
  const hiddenIds = useProjectStore((s) => s.hiddenComponentIds);
  const scene3dLayers = useProjectStore((s) => s.scene3dLayers);
  const renderResolution = useProjectStore((s) => s.renderResolution);
  const projectName = useProjectStore((s) => s.project?.name) || "Site";
  const editScope = useProjectStore((s) => s.editScope);
  const lockedExceptionIds = useProjectStore((s) => s.lockedExceptionIds);
  const activeDraftId = useProjectStore((s) => s.activeDraft?.draftId ?? null);
  const federatedComponents = useProjectStore((s) => s.federatedComponents);
  const viewportClip = useProjectStore((s) => s.viewportClip);
  const setViewportClip = useProjectStore((s) => s.setViewportClip);
  const sectionClipLine = useProjectStore((s) => s.sectionClipLine);
  const namedSectionPlanes = useProjectStore((s) => s.namedSectionPlanes);
  const toggleNamedSectionFlip = useProjectStore((s) => s.toggleNamedSectionFlip);
  const osDarkMode = useDeviceDarkMode();
  const [printLight, setPrintLight] = useState(false);
  useEffect(() => {
    const onBeforePrint = () => setPrintLight(true);
    const onAfterPrint = () => setPrintLight(false);
    window.addEventListener("beforeprint", onBeforePrint);
    window.addEventListener("afterprint", onAfterPrint);
    return () => {
      window.removeEventListener("beforeprint", onBeforePrint);
      window.removeEventListener("afterprint", onAfterPrint);
    };
  }, []);
  const deviceDarkMode = osDarkMode && !printLight;
  const activeClashFocus = useProjectStore((s) => s.activeClashFocus);
  const setActiveClashFocus = useProjectStore((s) => s.setActiveClashFocus);

  const [nativeReadyTick, setNativeReadyTick] = useState(0);
  const [cadReadyTick, setCadReadyTick] = useState(0);
  const [showEnvelopeCladding, setShowEnvelopeCladding] = useState(false);
  const [showFederatedReference, setShowFederatedReference] = useState(true);
  const [mepfOverlayMode, setMepfOverlayMode] = useState<"systems" | "velocity" | "thermal_cfd" | "clashes">("systems");
  const refMap = useRef<Map<string, THREE.Group>>(new Map());
  const geomIncludesScaleRef = useRef<Map<string, boolean>>(new Map());
  const orbitRef = useRef<ComponentRef<typeof OrbitControls> | null>(null);
  const transformRef = useRef<ComponentRef<typeof TransformControls> | null>(null);
  const draggingElementIdRef = useRef<string | null>(null);
  const beforeGroupRef = useRef<THREE.Group | null>(null);
  const afterGroupRef = useRef<THREE.Group | null>(null);
  const [selectedGroup, setSelectedGroup] = useState<THREE.Group | null>(null);

  const federatedIdSet = useMemo(
    () => new Set(federatedComponents.map((c) => c.id)),
    [federatedComponents],
  );

  const allComponents = useMemo(() => {
    const base = expandOccurrencePatterns(editableModel);
    if (federatedComponents.length === 0) return base;
    const baseIds = new Set(base.map((c) => c.id));
    const uniqueFederated = federatedComponents.filter((c) => !baseIds.has(c.id));
    return [...base, ...uniqueFederated];
  }, [editableModel, federatedComponents]);

  const hasEnvelopeCladding = useMemo(
    () => allComponents.some(isEnvelopeCladdingComponent),
    [allComponents],
  );

  const hasSteelStructure = useMemo(
    () => allComponents.some(isSteelConnectionComponent),
    [allComponents],
  );

  const hasForeignFederated = useMemo(
    () =>
      allComponents.some((comp) =>
        isComponentReadOnlyForStudio(comp, activeStudio, federatedIdSet.has(comp.id)).readOnly,
      ),
    [allComponents, activeStudio, federatedIdSet],
  );

  const visibleComponents = useMemo(() => {
    return allComponents.filter((comp) => {
      if (!isComponentDisplayVisible(comp, overrides, hiddenIds)) return false;
      if (!isComponentVisibleInUnifiedLayers(comp, scene3dLayers)) return false;
      const ownership = isComponentReadOnlyForStudio(comp, activeStudio, federatedIdSet.has(comp.id));
      if (ownership.readOnly && !showFederatedReference) return false;
      if (
        activeStudio === "structural" &&
        hasSteelStructure &&
        !showEnvelopeCladding &&
        isEnvelopeCladdingComponent(comp)
      ) {
        return false;
      }
      if (activeStudio === "architecture" && storeySliceIndex !== null) {
        const floorIdx =
          typeof comp.universal?.geometry?.floor_index === "number"
            ? comp.universal.geometry.floor_index
            : Math.floor(Math.max(0, comp.transform.position[2]) / 3.6);
        if (floorIdx > storeySliceIndex) return false;
      }
      if (activeStudio === "mepf" && mepfSystemFilter !== "all") {
        const hay = `${comp.name} ${comp.category} ${comp.layer_group ?? ""}`.toLowerCase();
        if (!hay.includes(mepfSystemFilter) && !hay.includes("slab") && !hay.includes("column")) {
          return false;
        }
      }
      return true;
    });
  }, [
    allComponents,
    overrides,
    hiddenIds,
    scene3dLayers,
    activeStudio,
    federatedIdSet,
    showFederatedReference,
    hasSteelStructure,
    showEnvelopeCladding,
    storeySliceIndex,
    mepfSystemFilter,
  ]);

  // Revision Diff Map (prop activeModelDiff + editor.comparison fallback)
  const editorComparison = editor?.comparison ?? null;
  const { diffStatusByUid, removedGhostComponents } = useMemo(() => {
    const map = new Map<string, "added" | "removed" | "modified">();
    const ghosts: EditableModelComponent[] = [];

    if (activeModelDiff && Array.isArray(activeModelDiff.items)) {
      for (const item of activeModelDiff.items) {
        map.set(item.element_uid, item.change_type);
      }
    } else if (editorComparison && editorComparison.mode === "overlay") {
      const prevMap = new Map(editorComparison.previous.components.map((c) => [c.id, c]));
      const currMap = new Map(editorComparison.current.components.map((c) => [c.id, c]));
      for (const [id, curr] of currMap.entries()) {
        const prev = prevMap.get(id);
        if (!prev) {
          map.set(getComponentElementUid(curr), "added");
          map.set(id, "added");
        } else if (JSON.stringify(prev.transform) !== JSON.stringify(curr.transform) || JSON.stringify(prev.geometry) !== JSON.stringify(curr.geometry)) {
          map.set(getComponentElementUid(curr), "modified");
          map.set(id, "modified");
        }
      }
      for (const [id, prev] of prevMap.entries()) {
        if (!currMap.has(id)) {
          map.set(getComponentElementUid(prev), "removed");
          map.set(id, "removed");
          ghosts.push(prev);
        }
      }
    }

    return { diffStatusByUid: map, removedGhostComponents: ghosts };
  }, [activeModelDiff, editorComparison]);

  const { pooledBuckets, singleComponents, instancedDrawCalls, instancedElementCount } = useMemo(() => {
    const candidateForPool: EditableModelComponent[] = [];
    const nonPool: EditableModelComponent[] = [];
    for (const comp of visibleComponents) {
      const uid = getComponentElementUid(comp);
      const diffStatus = diffStatusByUid.get(uid) ?? diffStatusByUid.get(comp.id);
      const isClash =
        activeClashFocus?.componentAId === comp.id ||
        activeClashFocus?.componentAId === uid ||
        activeClashFocus?.componentBId === comp.id ||
        activeClashFocus?.componentBId === uid;
      const isSelectedSingle = selectedComponentIds.includes(comp.id) && !comp.occurrence_id && !comp.type_id;
      if (diffStatus || isClash || isSelectedSingle || comp.geometry.kind === "asset_instance") {
        nonPool.push(comp);
      } else {
        candidateForPool.push(comp);
      }
    }
    const { pools, singles } = partitionComponentsForPooledInstancing(candidateForPool, 2);
    const totalElements = pools.reduce((acc, b) => acc + b.components.length, 0);
    return {
      pooledBuckets: pools,
      singleComponents: [...nonPool, ...singles],
      instancedDrawCalls: pools.length,
      instancedElementCount: totalElements,
    };
  }, [visibleComponents, diffStatusByUid, activeClashFocus, selectedComponentIds]);

  const handleSelectWithHierarchy = (comp: EditableModelComponent, additive: boolean) => {
    const targetId = comp.occurrence_id ?? comp.id;
    const store = useProjectStore.getState();
    const nextIds = additive
      ? store.selectedIds.includes(targetId)
        ? store.selectedIds.filter((id) => id !== targetId)
        : [...store.selectedIds, targetId]
      : [targetId];
    store.setSelection({
      selectedIds: nextIds,
      activeInstance: {
        id: comp.id,
        occurrenceId: comp.occurrence_id ?? comp.id,
        patternId: comp.pattern_id ?? (typeof comp.metadata?.pattern_id === "string" ? comp.metadata.pattern_id : null),
        typeId: comp.type_id ?? (typeof comp.metadata?.type_id === "string" ? comp.metadata.type_id : null),
        zoneId: comp.zone_id ?? (typeof comp.metadata?.zone_id === "string" ? comp.metadata.zone_id : null),
        assemblyId: comp.assembly_id ?? (typeof comp.metadata?.assembly_id === "string" ? comp.metadata.assembly_id : null),
        hostComponentId: comp.host_component_id ?? (typeof comp.metadata?.host_component_id === "string" ? comp.metadata.host_component_id : null),
        locked: Boolean(comp.locked || store.lockedExceptionIds.includes(targetId)),
      },
      hierarchyPath: buildSelectionHierarchyPath(comp, projectName),
      directTargetIds: nextIds,
    });
    onSelectComponent?.(targetId, additive);
  };

  useEffect(() => {
    if (!editableModel) return;
    let cancelled = false;
    const detail = renderResolution === "simplified" ? "simplified" : "detailed";
    void loadNativeGeometry(editableModel.components, detail)
      .then(() => {
        if (!cancelled) setNativeReadyTick((t) => t + 1);
      })
      .catch(() => {});
    void loadCadMeshes(editableModel)
      .then(() => {
        if (!cancelled) setCadReadyTick((t) => t + 1);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [editableModel, renderResolution]);

  const { bounds, enuBounds, orbitTarget, defaultCameraPos } = useMemo(() => {
    if (!visibleComponents.length) {
      return {
        bounds: { minX: -12, maxX: 12, minZ: -12, maxZ: 12, maxY: 8 },
        enuBounds: { minX: -12, maxX: 12, minY: -12, maxY: 12, minZ: 0, maxZ: 8 },
        orbitTarget: [0, 2, 0] as [number, number, number],
        defaultCameraPos: [26, 20, 26] as [number, number, number],
      };
    }
    let minX = Infinity;
    let maxX = -Infinity;
    let minY = Infinity;
    let maxY = -Infinity;
    let minZ = Infinity;
    let maxZ = -Infinity;
    for (const c of visibleComponents) {
      const [x, y, z] = c.transform.position;
      minX = Math.min(minX, x - 2);
      maxX = Math.max(maxX, x + 2);
      minY = Math.min(minY, y - 2);
      maxY = Math.max(maxY, y + 2);
      minZ = Math.min(minZ, z - 1);
      maxZ = Math.max(maxZ, z + 2);
    }
    const cx = 0.5 * (minX + maxX);
    const cyThree = Math.max(1.5, 0.42 * (Math.max(0, minZ) + maxZ));
    const czThree = -0.5 * (minY + maxY);
    const span = Math.max(18, maxX - minX, maxY - minY, maxZ - minZ);
    const dist = Math.max(24, span * 0.92);
    return {
      bounds: { minX, maxX, minZ: -maxY, maxZ: -minY, maxY: maxZ },
      enuBounds: { minX, maxX, minY, maxY, minZ, maxZ },
      orbitTarget: [cx, cyThree, czThree] as [number, number, number],
      defaultCameraPos: [cx + dist * 0.85, cyThree + dist * 0.55, czThree + dist * 0.85] as [number, number, number],
    };
  }, [visibleComponents]);

  const activeClippingPlanes = useMemo(() => {
    const enuCenter: [number, number, number] = [
      0.5 * (enuBounds.minX + enuBounds.maxX),
      0.5 * (enuBounds.minY + enuBounds.maxY),
      0.5 * (enuBounds.minZ + enuBounds.maxZ),
    ];
    const planes: THREE.Plane[] = [...obliqueClipToThreePlanes(viewportClip, enuCenter)];
    if (sectionClipLine?.active) {
      planes.push(
        sectionLineToThreePlane(
          sectionClipLine.pxEnu,
          sectionClipLine.pyEnu,
          sectionClipLine.nxEnu,
          sectionClipLine.nyEnu,
        ),
      );
    }
    for (const sec of namedSectionPlanes) {
      if (sec.active) {
        planes.push(namedSectionToThreePlane(sec));
      }
    }
    return planes;
  }, [viewportClip, sectionClipLine, namedSectionPlanes, enuBounds]);

  const storeyLevels = useMemo(() => {
    const levels = new Set<number>();
    for (const c of allComponents) {
      const cat = String(c.category ?? "").toLowerCase();
      if (!cat.includes("slab") && !cat.includes("floor")) continue;
      const z = c.transform.position[2];
      const sz =
        c.geometry?.kind === "box" && Array.isArray(c.geometry.size)
          ? c.geometry.size[2]
          : 0;
      const topZ = z + (Number.isFinite(sz) ? Math.abs(sz) * 0.5 : 0);
      if (Number.isFinite(topZ) && topZ >= 0 && topZ <= 120) {
        levels.add(Math.round(topZ * 2) / 2);
      }
    }
    if (levels.size === 0) levels.add(0);
    return Array.from(levels).sort((a, b) => a - b).slice(0, 8);
  }, [allComponents]);

  const activeStudioPayload = studioResults[activeStudio];
  const studioOverlays = (activeStudioPayload?.overlays ?? {}) as Record<string, unknown>;
  const roomZones = useMemo(() => {
    const raw = studioOverlays.room_zones;
    if (!Array.isArray(raw)) return [];
    return raw as Array<{
      id?: string;
      name?: string;
      center_m?: [number, number, number];
      size_m?: [number, number, number];
      daylight_factor_pct?: number;
      color?: string;
    }>;
  }, [studioOverlays.room_zones]);

  const singleSelectedId = selectedComponentIds.length === 1 ? selectedComponentIds[0] : null;
  const singleSelectedComponent = useMemo(
    () => (singleSelectedId ? allComponents.find((c) => c.id === singleSelectedId) ?? null : null),
    [allComponents, singleSelectedId],
  );
  const selectedOwnership = useMemo(
    () =>
      singleSelectedComponent
        ? isComponentReadOnlyForStudio(
            singleSelectedComponent,
            activeStudio,
            federatedIdSet.has(singleSelectedComponent.id),
          )
        : { readOnly: false, ownerStudio: null },
    [singleSelectedComponent, activeStudio, federatedIdSet],
  );

  const activeTransformMode =
    editor &&
    singleSelectedId &&
    editor.tool !== "select" &&
    !selectedOwnership.readOnly &&
    !singleSelectedComponent?.locked
      ? editor.tool
      : null;

  useEffect(() => {
    if (!singleSelectedId) {
      const t = window.setTimeout(() => setSelectedGroup(null), 0);
      return () => window.clearTimeout(t);
    }
    const g = refMap.current.get(singleSelectedId) ?? null;
    const t = window.setTimeout(() => setSelectedGroup(g), 0);
    return () => window.clearTimeout(t);
  }, [singleSelectedId, visibleComponents]);

  useEffect(() => {
    const ctrl = transformRef.current;
    if (!ctrl || !activeTransformMode || !selectedGroup) return;
    const onDraggingChanged = (event: { value?: unknown }) => {
      const dragging = Boolean(event?.value);
      draggingElementIdRef.current = dragging ? singleSelectedId : null;
      if (orbitRef.current) {
        orbitRef.current.enabled = !dragging;
      }
    };
    const dispatcher = ctrl as unknown as {
      addEventListener?: (type: string, fn: (ev: { value?: unknown }) => void) => void;
      removeEventListener?: (type: string, fn: (ev: { value?: unknown }) => void) => void;
    };
    dispatcher.addEventListener?.("dragging-changed", onDraggingChanged);
    return () => {
      dispatcher.removeEventListener?.("dragging-changed", onDraggingChanged);
    };
  }, [singleSelectedId, activeTransformMode, selectedGroup]);

  const handleTransformMouseUp = () => {
    draggingElementIdRef.current = null;
    if (orbitRef.current) {
      orbitRef.current.enabled = true;
    }
    if (!editor || !singleSelectedId || !selectedGroup || !singleSelectedComponent || selectedOwnership.readOnly) {
      return;
    }

    const posStep = editor.snapMeters > 0 ? editor.snapMeters : 0;
    const rotStep = editor.rotationSnap > 0 ? editor.rotationSnap : 0;
    const scaleStep = editor.scaleSnap > 0 ? editor.scaleSnap : 0;
    const geomIncludesScale = geomIncludesScaleRef.current.get(singleSelectedId) ?? false;

    const nextPos: [number, number, number] = [
      snapTransformValue(selectedGroup.position.x, posStep),
      snapTransformValue(selectedGroup.position.y, posStep),
      snapTransformValue(selectedGroup.position.z, posStep),
    ];
    const nextRot: [number, number, number] = [
      snapTransformValue(THREE.MathUtils.radToDeg(selectedGroup.rotation.x), rotStep, 2),
      snapTransformValue(THREE.MathUtils.radToDeg(selectedGroup.rotation.y), rotStep, 2),
      snapTransformValue(THREE.MathUtils.radToDeg(selectedGroup.rotation.z), rotStep, 2),
    ];
    const baseScale = singleSelectedComponent.transform.scale;
    const rawScale: [number, number, number] = geomIncludesScale
      ? [
          selectedGroup.scale.x * baseScale[0],
          selectedGroup.scale.y * baseScale[1],
          selectedGroup.scale.z * baseScale[2],
        ]
      : [selectedGroup.scale.x, selectedGroup.scale.y, selectedGroup.scale.z];
    const nextScale: [number, number, number] = [
      Math.max(0.05, snapTransformValue(rawScale[0], scaleStep)),
      Math.max(0.05, snapTransformValue(rawScale[1], scaleStep)),
      Math.max(0.05, snapTransformValue(rawScale[2], scaleStep)),
    ];

    const changes: Array<{ id: string; transform: EditableModelComponent["transform"] }> = [
      {
        id: singleSelectedId,
        transform: {
          position: nextPos,
          rotation_deg: nextRot,
          scale: nextScale,
        },
      },
    ];
    const shouldStage3Scope =
      Boolean(projectId ?? editableModel?.project_id) &&
      (editScope !== "single_occurrence" || singleSelectedId.startsWith("occ::"));
    if (shouldStage3Scope) {
      void stageThreeScopeTransform({
        projectId: projectId ?? editableModel!.project_id,
        editScope,
        lockedExceptionIds,
        draftId: activeDraftId,
        baseRevisionId: editor.baseRevision?.id ?? null,
        studioId: activeStudio,
        patches: changes.map((c) => ({ id: c.id, transform: c.transform })),
        onSync2D: (patches) => onTransformSyncTo2D?.(patches),
      }).catch(() => {
        editor.commitTransforms(changes);
      });
    } else {
      editor.commitTransforms(changes);
      onTransformSyncTo2D?.(changes);
    }
    onTransformCommitted?.(changes);
  };

  const studioDef = STUDIO_REGISTRY[activeStudio];
  const ownerStudioLabel = selectedOwnership.ownerStudio
    ? STUDIO_REGISTRY[selectedOwnership.ownerStudio]?.label ?? selectedOwnership.ownerStudio
    : "Another Studio";

  return (
    <div
      data-testid="precision-cad-viewport"
      data-workflow-stage={activeWorkflowStage}
      data-studio-id={activeStudio}
      className="relative h-full w-full overflow-hidden bg-gradient-to-b from-slate-100 to-slate-200 dark:from-[#18191C] dark:to-[#18191C]"
    >
      {/* Floating CAD Controls Bar */}
      <div className="pointer-events-auto absolute left-28 right-28 top-3 z-20 flex flex-wrap items-center justify-center gap-1.5">
        <div className="flex flex-wrap items-center gap-1 rounded-xl border border-slate-200 bg-white/92 px-2 py-1 text-[11px] shadow-sm backdrop-blur-md dark:border-[#383C44] dark:bg-[#25272B]/92 dark:text-[#F1F2F4]">
          <span
            className={cn(
              "rounded-md px-2 py-0.5 font-semibold",
              deviceDarkMode && activeStudio === "architecture" ? "bg-white text-[#18191C]" : "text-white",
            )}
            style={
              deviceDarkMode && activeStudio === "architecture"
                ? undefined
                : { backgroundColor: studioDef.accentColor }
            }
          >
            {studioDef.label} CAD
          </span>
          <button
            type="button"
            onClick={() =>
              setCadProjection(cadProjection === "perspective" ? "orthographic" : "perspective")
            }
            className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-slate-200 bg-slate-50 px-2 py-1 font-medium text-slate-700 transition-colors duration-150 hover:bg-teal-50 hover:text-teal-800 dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#D1D5DB] dark:hover:bg-white/10 dark:hover:text-white"
            title="Toggle Perspective / Orthographic camera"
          >
            <Compass className="size-3.5" />
            <span>{cadProjection === "perspective" ? "Perspective" : "Ortho"}</span>
          </button>
          <button
            type="button"
            aria-pressed={showGridlines}
            onClick={() => setShowGridlines(!showGridlines)}
            className={cn(
              "inline-flex cursor-pointer items-center gap-1 rounded-lg border px-2 py-1 font-medium transition-colors duration-150",
              showGridlines
                ? "border-teal-200 bg-teal-50 text-teal-800 dark:border-white/40 dark:bg-white/12 dark:text-white"
                : "border-slate-200 bg-white text-slate-600 dark:border-[#383C44] dark:bg-[#25272B] dark:text-[#B8C0CC]",
            )}
          >
            <Grid3X3 className="size-3.5" />
            <span>Grid</span>
          </button>
          <button
            type="button"
            aria-pressed={showStoreyPlanes}
            onClick={() => setShowStoreyPlanes(!showStoreyPlanes)}
            className={cn(
              "inline-flex cursor-pointer items-center gap-1 rounded-lg border px-2 py-1 font-medium transition-colors duration-150",
              showStoreyPlanes
                ? "border-teal-200 bg-teal-50 text-teal-800 dark:border-white/40 dark:bg-white/12 dark:text-white"
                : "border-slate-200 bg-white text-slate-600 dark:border-[#383C44] dark:bg-[#25272B] dark:text-[#B8C0CC]",
            )}
          >
            <Layers className="size-3.5" />
            <span>Levels</span>
          </button>

          {hasForeignFederated && (
            <button
              type="button"
              data-testid="precision-cad-federated-toggle"
              aria-pressed={showFederatedReference}
              onClick={() => setShowFederatedReference((v) => !v)}
              className={cn(
                "inline-flex cursor-pointer items-center gap-1 rounded-lg border px-2 py-1 font-medium transition-colors duration-150",
                showFederatedReference
                  ? "border-teal-200 bg-teal-50 text-teal-800 dark:border-white/40 dark:bg-white/12 dark:text-white"
                  : "border-slate-200 bg-white text-slate-600 dark:border-[#383C44] dark:bg-[#25272B] dark:text-[#B8C0CC]",
              )}
              title="Toggle other studios' read-only federated reference layer"
            >
              {showFederatedReference ? <Eye className="size-3.5" /> : <EyeOff className="size-3.5" />}
              <span>Federated</span>
            </button>
          )}

          {activeStudio === "architecture" && (
            <>
              <select
                aria-label="Architecture render mode"
                value={archRenderMode}
                onChange={(e) =>
                  setArchRenderMode(
                    e.target.value as typeof archRenderMode,
                  )
                }
                className="cursor-pointer rounded-lg border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-700 dark:border-[#383C44] dark:bg-[#25272B] dark:text-[#D1D5DB]"
              >
                <option value="shaded">Shaded + Edges</option>
                <option value="clay">Clay Massing</option>
                <option value="hidden_line">Hidden Line</option>
                <option value="pbr">PBR Material</option>
                <option value="daylight">Daylight Heatmap</option>
                <option value="room_zones">Room Zones</option>
              </select>
              <select
                aria-label="Storey slicer"
                value={storeySliceIndex === null ? "all" : String(storeySliceIndex)}
                onChange={(e) =>
                  setStoreySliceIndex(e.target.value === "all" ? null : Number(e.target.value))
                }
                className="cursor-pointer rounded-lg border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-700 dark:border-[#383C44] dark:bg-[#25272B] dark:text-[#D1D5DB]"
              >
                <option value="all">All Storeys</option>
                {[0, 1, 2, 3, 4, 5].map((idx) => (
                  <option key={idx} value={idx}>
                    Up to Level {idx + 1}
                  </option>
                ))}
              </select>
            </>
          )}

          {activeStudio === "structural" && (
            <>
              <select
                aria-label="Structural 3D overlay"
                value={structuralOverlayMode}
                onChange={(e) =>
                  setStructuralOverlayMode(e.target.value as typeof structuralOverlayMode)
                }
                className="cursor-pointer rounded-lg border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-700 dark:border-[#383C44] dark:bg-[#25272B] dark:text-[#D1D5DB]"
              >
                <option value="none">Model Only</option>
                <option value="dcr">Stress Utilization</option>
                <option value="bmd">3D Bending Moment</option>
                <option value="sfd">3D Shear Force</option>
                <option value="axial">Axial Force</option>
                <option value="modal">Eigenmode Shape</option>
                <option value="shell_contour">Shell / Mat Contour</option>
              </select>
              {structuralOverlayMode === "modal" && (
                <label className="flex items-center gap-1 px-1 text-[10px] text-slate-600 dark:text-[#B8C0CC]">
                  <span>Scale</span>
                  <input
                    type="range"
                    min={0.2}
                    max={3}
                    step={0.2}
                    value={modalShapeScale}
                    onChange={(e) => setModalShapeScale(Number(e.target.value))}
                    className="w-14 cursor-pointer accent-blue-600"
                  />
                </label>
              )}
              {hasEnvelopeCladding && (
                <button
                  type="button"
                  aria-pressed={showEnvelopeCladding}
                  onClick={() => setShowEnvelopeCladding((v) => !v)}
                  className={cn(
                    "inline-flex cursor-pointer items-center gap-1 rounded-lg border px-2 py-1 font-medium transition-colors duration-150",
                    showEnvelopeCladding
                      ? "border-blue-200 bg-blue-50 text-blue-800 dark:border-[#93C5FD]/40 dark:bg-[#1A2B42] dark:text-[#93C5FD]"
                      : "border-amber-200 bg-amber-50 text-amber-800 dark:border-[#F5B94A]/40 dark:bg-[#332714] dark:text-[#FCD581]",
                  )}
                  title="Toggle roof & wall sheeting to expose structural steel frame and connection details"
                >
                  <Eye className="size-3.5" />
                  <span>{showEnvelopeCladding ? "Hide Cladding" : "Frame + Connections"}</span>
                </button>
              )}
            </>
          )}

          {activeStudio === "mepf" && (
            <>
              <select
                aria-label="MEPF overlay mode"
                value={mepfOverlayMode}
                onChange={(e) => setMepfOverlayMode(e.target.value as typeof mepfOverlayMode)}
                className="cursor-pointer rounded-lg border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-700 dark:border-[#383C44] dark:bg-[#25272B] dark:text-[#D1D5DB]"
              >
                <option value="systems">System Colors</option>
                <option value="velocity">Velocity Gradients</option>
                <option value="thermal_cfd">Thermal / Airflow Slice</option>
                <option value="clashes">Plenum Clearances</option>
              </select>
              <select
                aria-label="MEPF system filter"
                value={mepfSystemFilter}
                onChange={(e) => setMepfSystemFilter(e.target.value)}
                className="cursor-pointer rounded-lg border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-700 dark:border-[#383C44] dark:bg-[#25272B] dark:text-[#D1D5DB]"
              >
                <option value="all">All Systems</option>
                <option value="supply">Supply Air</option>
                <option value="return">Return Air</option>
                <option value="chw">Chilled Water</option>
                <option value="fire">Fire Protection</option>
                <option value="power">Electrical Power</option>
              </select>
            </>
          )}
        </div>
      </div>

      {/* Read-Only Federated Ownership Badge (blocks TransformControls) */}
      {selectedOwnership.readOnly && singleSelectedComponent && (
        <div
          data-testid="precision-cad-readonly-badge"
          className="pointer-events-auto absolute left-1/2 top-14 z-20 flex -translate-x-1/2 items-center gap-1.5 rounded-lg border border-amber-200 bg-amber-50/95 px-3 py-1 text-[11px] font-semibold text-amber-900 shadow-sm dark:border-[#F5B94A]/40 dark:text-[#FDE68A]"
        >
          <Lock className="size-3.5 text-amber-700 dark:text-[#FCD581]" />
          <span>Owned by {ownerStudioLabel} — Read-only</span>
        </div>
      )}

      {/* 3D Clash Focus Indicator */}
      {activeClashFocus && (
        <div
          data-testid="precision-cad-clash-focus-badge"
          className="pointer-events-auto absolute right-4 top-14 z-20 flex items-center gap-2 rounded-lg border border-red-200 bg-white/95 px-2.5 py-1.5 text-[11px] font-medium text-slate-900 shadow-sm dark:border-[#F87171]/40 dark:bg-[#25272B]/95 dark:text-[#F1F2F4]"
        >
          <AlertTriangle className="size-3.5 text-red-600 dark:text-[#F87171]" />
          <span>{activeClashFocus.label || `Clash #${activeClashFocus.issueId}`}</span>
          <button
            type="button"
            aria-label="Clear clash focus"
            onClick={() => setActiveClashFocus(null)}
            className="cursor-pointer rounded p-0.5 text-slate-500 transition-colors hover:bg-slate-100 hover:text-slate-900 dark:text-[#B8C0CC] dark:hover:bg-[#2E3137] dark:hover:text-[#F1F2F4]"
          >
            <X className="size-3" />
          </button>
        </div>
      )}

      {/* 3D Revision Diff Legend */}
      {diffStatusByUid.size > 0 && (
        <div
          data-testid="precision-cad-diff-legend"
          className="pointer-events-none absolute left-4 top-14 z-20 flex items-center gap-2 rounded-lg border border-slate-200 bg-white/95 px-2.5 py-1 text-[10.5px] font-medium text-slate-700 shadow-xs dark:border-[#383C44] dark:bg-[#25272B]/95 dark:text-[#D1D5DB]"
        >
          <span className="inline-flex items-center gap-1">
            <span className="size-2 rounded-full bg-emerald-500" /> Added
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="size-2 rounded-full bg-amber-500" /> Modified
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="size-2 rounded-full bg-red-500" /> Removed
          </span>
        </div>
      )}

      {/* Empty model helper */}
      {visibleComponents.length === 0 && (
        <div className="pointer-events-none absolute inset-x-0 top-16 z-10 flex justify-center">
          <div className="inline-flex items-center gap-2 rounded-xl border border-slate-200 bg-white/90 px-3 py-1.5 text-xs text-slate-600 shadow-sm dark:border-[#383C44] dark:bg-[#25272B]/90 dark:text-[#B8C0CC]">
            <BoxIcon className="size-3.5 text-teal-700 dark:text-[#75D4C5]" />
            <span>
              Precision {studioDef.label} CAD Viewport ready · Run solver in Inspector or ask Assistant to synthesize 3D geometry
            </span>
          </div>
        </div>
      )}

      <Canvas
        shadows
        dpr={[1, 2]}
        gl={{ localClippingEnabled: true, preserveDrawingBuffer: true }}
        onCreated={({ gl }) => {
          gl.localClippingEnabled = true;
        }}
        onPointerMissed={() => {
          useProjectStore.getState().clearSelection();
          onSelectComponent?.(null);
        }}
        className="h-full w-full"
      >
        <LodMetricsReporter
          orbitTarget={orbitTarget}
          instancedDrawCalls={instancedDrawCalls}
          instancedElementCount={instancedElementCount}
          renderResolution={renderResolution}
        />
        <color attach="background" args={[deviceDarkMode ? "#18191C" : archRenderMode === "hidden_line" ? "#f8fafc" : "#f1f5f9"]} />
        {cadProjection === "perspective" ? (
          <PerspectiveCamera makeDefault position={defaultCameraPos} fov={42} near={0.1} far={2000} />
        ) : (
          <OrthographicCamera makeDefault position={defaultCameraPos} zoom={14} near={-500} far={2000} />
        )}

        <ambientLight intensity={archRenderMode === "clay" ? 0.85 : 0.78} />
        <hemisphereLight args={["#f8fafc", "#94a3b8", 0.75]} />
        <directionalLight position={[28, 42, 22]} intensity={1.25} castShadow />
        <directionalLight position={[-24, 22, -18]} intensity={0.62} />

        <OrbitControls
          ref={orbitRef}
          makeDefault
          target={orbitTarget}
          enableDamping
          dampingFactor={0.08}
        />

        <ClashFocusCameraController focus={activeClashFocus} orbitRef={orbitRef} />

        {compareActive && compareMode === "split_wipe" && (
          <SplitWipeScissorRenderer
            splitRatio={compareSplitRatio}
            beforeGroupRef={beforeGroupRef}
            afterGroupRef={afterGroupRef}
          />
        )}

        {showGridlines && (
          <Grid
            args={[140, 140]}
            cellSize={2}
            cellThickness={0.5}
            cellColor={deviceDarkMode ? "#353A42" : "#cbd5e1"}
            sectionSize={10}
            sectionThickness={1}
            sectionColor={deviceDarkMode ? "#4B535F" : "#94a3b8"}
            fadeDistance={deviceDarkMode ? 120 : 200}
            fadeStrength={deviceDarkMode ? 1.5 : 1}
            infiniteGrid
          />
        )}

        {showStoreyPlanes &&
          storeyLevels.map((elev) => (
            <mesh key={`level-${elev}`} position={[0, elev, 0]} rotation={[-Math.PI / 2, 0, 0]}>
              <planeGeometry args={[Math.max(18, bounds.maxX - bounds.minX + 6), Math.max(18, bounds.maxZ - bounds.minZ + 6)]} />
              <meshBasicMaterial color={deviceDarkMode ? "#ffffff" : "#0f766e"} transparent opacity={0.025} depthWrite={false} side={THREE.DoubleSide} />
              <Edges color={deviceDarkMode ? "#ffffff" : "#0f766e"} />
            </mesh>
          ))}

        {/* Root ENU Z-up transform matching sandbox-geometry.ts & ComponentPreview3D */}
        <group rotation={[-Math.PI / 2, 0, 0]}>
          {/* Architectural Room Zone Overlays */}
          {activeStudio === "architecture" &&
            (archRenderMode === "room_zones" || archRenderMode === "daylight") &&
            roomZones.map((rz, idx) => {
              const [cx, cy, cz] = rz.center_m ?? [idx * 4 - 4, 0, 1.5];
              const [sx, sy, sz] = rz.size_m ?? [4, 4, 3];
              const df = rz.daylight_factor_pct ?? 2.2;
              const zoneColor =
                archRenderMode === "daylight"
                  ? df >= 2.5
                    ? "#22c55e"
                    : df >= 1.5
                      ? "#eab308"
                      : "#ef4444"
                  : rz.color || "#0d9488";
              return (
                <mesh key={rz.id ?? `rz-${idx}`} position={[cx, cy, cz]}>
                  <boxGeometry args={[sx, sy, sz]} />
                  <meshStandardMaterial color={zoneColor} transparent opacity={0.28} />
                  <Edges color={zoneColor} />
                </mesh>
              );
            })}

          {/* Structural 3D Overlays */}
          {activeStudio === "structural" && structuralOverlayMode !== "none" && (
            <StructuralOverlayMeshes
              mode={structuralOverlayMode}
              overlays={studioOverlays}
              bounds={enuBounds}
            />
          )}

          {/* MEPF Thermal / Airflow Slice */}
          {activeStudio === "mepf" && (
            <MepfThermalSlice bounds={enuBounds} mode={mepfOverlayMode} />
          )}

          {/* 3D Clash Focus Bounding Sphere */}
          {activeClashFocus && <ClashFocusMarker focus={activeClashFocus} />}

          {/* Interactive Oblique & Named Section Plane Helpers (ENU Z-up) */}
          <SectionPlaneHelperOverlay
            clip={viewportClip}
            namedSections={namedSectionPlanes}
            enuBounds={enuBounds}
            onFlipOblique={() =>
              setViewportClip({ ...viewportClip, flipped: !viewportClip.flipped })
            }
            onFlipNamed={(id) => toggleNamedSectionFlip(id)}
          />

          {/* After / Staged Mesh Group for Compare Modes */}
          <group
            ref={afterGroupRef}
            name="compare-after-staged-group"
            visible={!compareActive || compareMode !== "before"}
          >
            {/* Assistant Unified Draft 3D Ghost Preview Overlay (never clobbers manualDirty3d) */}
            {(isDraftPreviewActive || compareActive) && staged3dDiff && (
              <group name="assistant-draft-ghost-previews">
                {(staged3dDiff.ghostBoxes ?? []).map((box, idx) => (
                  <mesh
                    key={`draft-box-${box.id ?? box.label}-${idx}`}
                    position={[box.center_m[0], box.center_m[1], box.center_m[2]]}
                  >
                    <boxGeometry
                      args={[
                        Math.max(0.1, box.size_m[0]),
                        Math.max(0.1, box.size_m[1]),
                        Math.max(0.1, box.size_m[2]),
                      ]}
                    />
                    <meshStandardMaterial
                      color={box.color || "#0f766e"}
                      transparent
                      opacity={compareActive && compareMode !== "overlay" ? 0.85 : 0.28}
                      depthWrite={compareActive && compareMode !== "overlay"}
                    />
                    <Edges color={box.color || "#14b8a6"} />
                  </mesh>
                ))}
                {(staged3dDiff.ghostComponents ?? []).map((ghost) => (
                  <ComponentMeshItem
                    key={`draft-comp-${ghost.id}`}
                    component={ghost}
                    selected={false}
                    nativeReadyTick={nativeReadyTick}
                    cadReadyTick={cadReadyTick}
                    color="#14b8a6"
                    wireframe={!compareActive || compareMode === "overlay"}
                    opacity={compareActive && compareMode !== "overlay" ? 0.92 : 0.36}
                    showEdges
                    edgeColor="#0f766e"
                    roughness={0.7}
                    metalness={0.1}
                    modalActive={false}
                    modalScale={1}
                    clippingPlanes={activeClippingPlanes}
                    draggingElementIdRef={draggingElementIdRef}
                    onSelect={() => {}}
                    registerRef={() => {}}
                  />
                ))}
              </group>
            )}

            {/* Staged Pipeline Read-Only Ghost Preview Envelopes */}
            {pipelineGhostBoxes.length > 0 && (
              <group name="pipeline-ghost-previews">
                {pipelineGhostBoxes.map((box, idx) => (
                  <mesh
                    key={`${box.label}-${idx}`}
                    position={[box.center_m[0], box.center_m[1], box.center_m[2]]}
                  >
                    <boxGeometry
                      args={[
                        Math.max(0.1, box.size_m[0]),
                        Math.max(0.1, box.size_m[1]),
                        Math.max(0.1, box.size_m[2]),
                      ]}
                    />
                    <meshStandardMaterial
                      color={box.color || "#38bdf8"}
                      transparent
                      opacity={0.22}
                      depthWrite={false}
                    />
                    <Edges color={box.color || "#0284c7"} />
                  </mesh>
                ))}
              </group>
            )}

            {/* Staged comparison components when in split-wipe / after mode */}
            {compareActive &&
              compareMode !== "before" &&
              singleComponents.map((component) => {
                const uid = getComponentElementUid(component);
                const diffStatus = diffStatusByUid.get(uid) ?? diffStatusByUid.get(component.id);
                if (diffStatus === "removed") return null;
                return (
                  <ComponentMeshItem
                    key={`after-${component.id}`}
                    component={component}
                    selected={selectedComponentIds.includes(component.id)}
                    nativeReadyTick={nativeReadyTick}
                    cadReadyTick={cadReadyTick}
                    renderResolution={renderResolution}
                    color={diffStatus === "added" ? "#10b981" : diffStatus === "modified" ? "#f59e0b" : component.material?.color || "#94a3b8"}
                    wireframe={false}
                    opacity={1}
                    showEdges
                    deviceDarkMode={deviceDarkMode}
                    roughness={component.material?.roughness ?? 0.55}
                    metalness={component.material?.metalness ?? 0.2}
                    modalActive={false}
                    modalScale={1}
                    clippingPlanes={activeClippingPlanes}
                    draggingElementIdRef={draggingElementIdRef}
                    onSelect={(_id, additive) => handleSelectWithHierarchy(component, additive)}
                    registerRef={() => {}}
                  />
                );
              })}

            {compareActive && compareMode !== "before" && pooledBuckets.map((bucket) => (
              <PooledInstancedBucketMesh
                key={`after-pool-${bucket.poolKey}`}
                bucket={bucket}
                selectedIds={selectedComponentIds}
                nativeReadyTick={nativeReadyTick}
                cadReadyTick={cadReadyTick}
                renderResolution={renderResolution}
                deviceDarkMode={deviceDarkMode}
                clippingPlanes={activeClippingPlanes}
                onSelectOccurrence={handleSelectWithHierarchy}
              />
            ))}
          </group>

          {/* Before / Saved Model Group */}
          <group
            ref={beforeGroupRef}
            name="compare-before-saved-group"
            visible={!compareActive || compareMode !== "after"}
          >
            {/* Removed Diff Ghosts */}
            {removedGhostComponents.map((ghost) => (
              <ComponentMeshItem
                key={`removed-${ghost.id}`}
                component={ghost}
                selected={false}
                nativeReadyTick={nativeReadyTick}
                cadReadyTick={cadReadyTick}
                color="#ef4444"
                wireframe={false}
                opacity={compareActive ? 0.9 : 0.35}
                showEdges
                edgeColor="#ef4444"
                roughness={0.7}
                metalness={0.1}
                modalActive={false}
                modalScale={1}
                clippingPlanes={activeClippingPlanes}
                draggingElementIdRef={draggingElementIdRef}
                onSelect={() => {}}
                registerRef={() => {}}
              />
            ))}

            {/* Scene-wide pooled THREE.InstancedMesh buckets keyed by (type_id, material_key) with MeshBVH & THREE.LOD */}
            <group name="pooled-instanced-occurrences">
              {pooledBuckets.map((bucket) => (
                <PooledInstancedBucketMesh
                  key={bucket.poolKey}
                  bucket={bucket}
                  selectedIds={selectedComponentIds}
                  nativeReadyTick={nativeReadyTick}
                  cadReadyTick={cadReadyTick}
                  renderResolution={renderResolution}
                  deviceDarkMode={deviceDarkMode}
                  clippingPlanes={activeClippingPlanes}
                  onSelectOccurrence={handleSelectWithHierarchy}
                />
              ))}
            </group>

            {/* Editable & Federated Model Components (all authored in ENU Z-up) */}
            <group>
              {singleComponents.map((component) => {
                const isSelected = selectedComponentIds.includes(component.id);
                const utilEntry = componentUtilizations[component.id];
                const ownership = isComponentReadOnlyForStudio(
                  component,
                  activeStudio,
                  federatedIdSet.has(component.id),
                );
                const uid = getComponentElementUid(component);
                const diffStatus = diffStatusByUid.get(uid) ?? diffStatusByUid.get(component.id);
                if (compareActive && compareMode === "split_wipe" && diffStatus === "added") {
                  return null;
                }

                const isClashA = activeClashFocus?.componentAId === component.id || activeClashFocus?.componentAId === uid;
                const isClashB = activeClashFocus?.componentBId === component.id || activeClashFocus?.componentBId === uid;
                const isClashDimmed = Boolean(activeClashFocus && !isClashA && !isClashB);

                const isClay = activeStudio === "architecture" && archRenderMode === "clay";
                const isHiddenLine = activeStudio === "architecture" && archRenderMode === "hidden_line";
                const useDcr =
                  (activeStudio === "structural" && structuralOverlayMode === "dcr") ||
                  utilizationHeatmapEnabled;

                const baseColor = isClay
                  ? "#e2e8f0"
                  : isHiddenLine
                    ? deviceDarkMode
                      ? "#25272B"
                      : "#ffffff"
                    : useDcr && utilEntry
                      ? dcrColor(utilEntry.utilization)
                      : activeStudio === "mepf" && mepfOverlayMode === "systems"
                        ? resolveMepfColor(component)
                        : component.material?.color || "#94a3b8";

                const color = isClashA
                  ? "#ef4444"
                  : isClashB
                    ? "#f59e0b"
                    : diffStatus === "added"
                      ? "#10b981"
                      : diffStatus === "removed"
                        ? "#ef4444"
                        : diffStatus === "modified"
                          ? "#f59e0b"
                          : baseColor;

                const opacity = isClashDimmed
                  ? 0.18
                  : diffStatus === "removed"
                    ? 0.35
                    : ownership.readOnly
                      ? Math.max(0.1, Math.min(1, federatedUnderlayOpacity))
                      : isHiddenLine
                        ? 0.96
                        : 1;

                return (
                  <ComponentMeshItem
                    key={component.id}
                    component={component}
                    selected={isSelected}
                    nativeReadyTick={nativeReadyTick}
                    cadReadyTick={cadReadyTick}
                    renderResolution={renderResolution}
                    color={color}
                    wireframe={diffStatus === "modified"}
                    opacity={opacity}
                    showEdges={
                      archRenderMode === "shaded" ||
                      activeStudio === "structural" ||
                      isHiddenLine ||
                      isSelected ||
                      diffStatus === "modified"
                    }
                    deviceDarkMode={deviceDarkMode}
                    edgeColor={
                      diffStatus === "modified"
                        ? "#f59e0b"
                        : isHiddenLine
                          ? deviceDarkMode
                            ? "#B8C0CC"
                            : "#334155"
                          : undefined
                    }
                    roughness={isClay ? 0.92 : component.material?.roughness ?? 0.55}
                    metalness={isClay ? 0.05 : component.material?.metalness ?? 0.2}
                    modalActive={activeStudio === "structural" && structuralOverlayMode === "modal"}
                    modalScale={modalShapeScale}
                    clippingPlanes={activeClippingPlanes}
                    draggingElementIdRef={draggingElementIdRef}
                    onSelect={(_id, additive) => handleSelectWithHierarchy(component, additive)}
                    registerRef={(id, node, geomIncludesScale) => {
                      if (node) {
                        refMap.current.set(id, node);
                        geomIncludesScaleRef.current.set(id, geomIncludesScale);
                      } else {
                        refMap.current.delete(id);
                        geomIncludesScaleRef.current.delete(id);
                      }
                    }}
                  />
                );
              })}
            </group>
          </group>
        </group>

        {activeTransformMode && selectedGroup && (
          <TransformControls
            ref={transformRef}
            object={selectedGroup}
            mode={activeTransformMode as "translate" | "rotate" | "scale"}
            translationSnap={editor && editor.snapMeters > 0 ? editor.snapMeters : null}
            rotationSnap={editor && editor.rotationSnap > 0 ? THREE.MathUtils.degToRad(editor.rotationSnap) : null}
            scaleSnap={editor && editor.scaleSnap > 0 ? editor.scaleSnap : null}
            onMouseUp={handleTransformMouseUp}
          />
        )}

        <GizmoHelper alignment="bottom-right" margin={[72, 72]}>
          <GizmoViewcube
            color={deviceDarkMode ? "#25272B" : "#f8fafc"}
            strokeColor={deviceDarkMode ? "#4A505A" : "#cbd5e1"}
            textColor={deviceDarkMode ? "#F1F2F4" : "#0f172a"}
            hoverColor={deviceDarkMode ? "#FFFFFF" : "#0f766e"}
          />
        </GizmoHelper>
      </Canvas>

      {/* Bottom-left coordinate/status pill */}
      <div className="pointer-events-none absolute bottom-3 left-28 z-20 flex items-center gap-2 rounded-lg border border-slate-200 bg-white/90 px-2.5 py-1 text-[10.5px] font-medium text-slate-600 shadow-xs dark:border-[#383C44] dark:bg-[#25272B]/90 dark:text-[#B8C0CC]">
        <Eye className="size-3 text-teal-700 dark:text-white" />
        <span>
          {visibleComponents.length < allComponents.length
            ? `${visibleComponents.length} / ${allComponents.length} elements · ${allComponents.length - visibleComponents.length} ${
                activeStudio === "structural" && !showEnvelopeCladding ? "cladding " : ""
              }hidden`
            : `${visibleComponents.length} element${visibleComponents.length === 1 ? "" : "s"}`}{" "}
          · {cadProjection === "perspective" ? "Perspective" : "Orthographic"} ·{" "}
          {activeStudio.toUpperCase()}
        </span>
      </div>
    </div>
  );
}
