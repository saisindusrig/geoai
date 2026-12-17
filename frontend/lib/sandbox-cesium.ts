import * as THREE from "three";
import { readPlatform, platformMembers } from "./parametric-platform";
import type * as CesiumTypes from "cesium";
import type { EditableModelComponent, EditableModelDocument } from "@/lib/types";
import type { XrayMode } from "@/stores/projectStore";
import { isComponentDisplayVisible, useProjectStore } from "@/stores/projectStore";
import { componentObject, releaseComponentObject, utilizationHeatmapHex } from "@/lib/sandbox-geometry";
import { nativeKey } from "@/lib/native-catalog";
import { hardwareGeometrySignature } from "@/lib/hardware-geometry";
import { detailingGeometrySignature } from "@/lib/detailing-geometry";
import { geotechGeometrySignature } from "@/lib/geotech-geometry";
import { structuralGeometrySignature } from "@/lib/structural-geometry";
import { archGeometrySignature } from "@/lib/arch-geometry";
import { mepGeometrySignature } from "@/lib/mep-geometry";
import { transportGeometrySignature } from "@/lib/transport-geometry";
import { specialInfraGeometrySignature } from "@/lib/special-infra-geometry";
import { tempWorksGeometrySignature } from "@/lib/temp-works-geometry";
import { clipGeometry, clipPlanes, type AnalysisClip } from "./editor-clipping";
import {
  componentRole,
  componentDisplayName,
  classifyComponentTier,
  ENGINEERING_TIER_ORDER,
} from "./component-presentation";
import { displayMaterial } from "./display-material";

const INTERNAL_LAYERS = new Set([
  "rebar_cages",
  "pt_ducts",
  "gusset_plates",
  "bolts_fasteners",
  "shear_studs",
  "base_plates",
  "expansion_joints",
]);
const STEEL_LAYERS = new Set(["steel", "trusses", "bracing", "cables", "bearings", "girders", "diaphragms", "railings", "lighting"]);
const CONCRETE_LAYERS = new Set([
  "piers", "pier_caps", "columns", "column", "beams", "beam", "shear_core", "core",
  "deck", "slabs", "slab", "cantilevers", "stairs", "ramps", "pile_caps", "footings",
  "raft", "plinth_beams", "abutments", "wingwalls", "concrete", "foundation", "foundations", "blinding", "grout_pad", "manhole",
]);
const ENVELOPE_LAYERS = new Set(["cladding", "glazing", "facade", "roofing", "shells", "thin_shell", "tensile_roof", "wall", "partition", "door", "window", "barriers", "barrier", "asphalt", "road", "markings", "shoulder", "railings"]);

export const DCR_HEATMAP_EMERALD = "#10B981";
export const DCR_HEATMAP_AMBER = "#F59E0B";
export const DCR_HEATMAP_CRIMSON = "#EF4444";

/**
 * Display-only FEA DCR heatmap palette:
 * - 0.00–0.70 -> emerald (#10B981)
 * - 0.70–0.95 -> amber (#F59E0B)
 * - > 0.95    -> crimson (#EF4444)
 */
export function dcrHeatmapHex(dcr: number): string {
  if (!Number.isFinite(dcr)) return "#64748B";
  if (dcr <= 0.70) return DCR_HEATMAP_EMERALD;
  if (dcr <= 0.95) return DCR_HEATMAP_AMBER;
  return DCR_HEATMAP_CRIMSON;
}

/**
 * Resolve solved FEA DCR telemetry attached directly to a compiled component
 * (or fallback to the store's componentUtilizations lookup map).
 */
export function resolveComponentDcr(
  component: EditableModelComponent,
  componentUtilizations?: Record<string, { utilization: number }>,
): number | null {
  const meta = component.metadata;
  const metaCandidates = [meta?.dcr, meta?.governing_dcr, meta?.utilization_ratio];
  for (const val of metaCandidates) {
    if (typeof val === "number" && Number.isFinite(val) && val >= 0) {
      return val;
    }
  }
  const bimVal = component.universal?.bim?.properties?.CodeUtilizationRatio;
  if (typeof bimVal === "number" && Number.isFinite(bimVal) && bimVal >= 0) {
    return bimVal;
  }
  const entry = componentUtilizations?.[component.name] ?? componentUtilizations?.[component.id];
  if (entry && typeof entry.utilization === "number" && Number.isFinite(entry.utilization) && entry.utilization >= 0) {
    return entry.utilization;
  }
  return null;
}

export function resolveComponentDisplayAlpha(
  component: EditableModelComponent,
  ghost: boolean,
  xrayMode: XrayMode = "off",
  displayOpacity: Record<string, number> = {},
  groundOpacity = 1.0,
): number {
  if (ghost) return 0.25;
  if (typeof displayOpacity[component.id] === "number") {
    return Math.max(0.1, Math.min(1, displayOpacity[component.id]));
  }
  const cat = component.category.toLowerCase();
  const isEarthworkLayer =
    component.material_family === "earthwork" ||
    cat === "grading" ||
    cat === "excavation" ||
    cat === "backfill";
  if (groundOpacity < 0.99 && isEarthworkLayer) {
    return Math.max(0.08, Math.min(1.0, groundOpacity));
  }
  if (xrayMode === "concrete") {
    if (INTERNAL_LAYERS.has(cat) || STEEL_LAYERS.has(cat) || Boolean(component.metadata?.steel_profile)) return 1.0;
    if (CONCRETE_LAYERS.has(cat) || component.material_family === "concrete") return 0.22;
    if (ENVELOPE_LAYERS.has(cat)) return 0.16;
    if (cat === "excavation" || cat === "grading") return 0.15;
    return 0.3;
  }
  if (xrayMode === "envelope") {
    if (ENVELOPE_LAYERS.has(cat) || component.structural_tier === "outer_envelope_finishes") return 0.15;
    return 1.0;
  }
  return 1.0;
}

function createComponentShaderAppearance(
  Cesium: typeof CesiumTypes,
  translucent: boolean,
  visualMetal: boolean,
  visualGlazed: boolean,
) {
  const f0 = visualMetal ? "0.72" : visualGlazed ? "0.28" : "0.04";
  const iblWeight = visualMetal ? "0.42" : visualGlazed ? "0.48" : "0.08";
  const shininess = Math.max(4, 48 * (1 - (visualMetal ? 0.38 : visualGlazed ? 0.25 : 0.92))).toFixed(1);
  const specWeight = (visualMetal ? 0.22 : visualGlazed ? 0.26 : 0.015).toFixed(3);
  const grainScale = visualMetal || visualGlazed ? "0.008*grain" : "0.022*grain";

  return new Cesium.PerInstanceColorAppearance({
    translucent,
    closed: true,
    vertexShaderSource: `in vec3 position3DHigh; in vec3 position3DLow; in vec3 normal; in vec4 color; in float batchId; in vec3 surfacePosition;
      out vec3 v_positionEC; out vec3 v_normalEC; out vec4 v_color; out vec3 v_surface;
      void main(){vec4 p=czm_computePosition();v_positionEC=(czm_modelViewRelativeToEye*p).xyz;v_normalEC=czm_normal*normal;v_color=color;v_surface=surfacePosition;gl_Position=czm_modelViewProjectionRelativeToEye*p;}`,
    // Display finish + sky-dome / warm ground-bounce IBL only; no engineering material properties are inferred.
    fragmentShaderSource: `in vec3 v_positionEC; in vec3 v_normalEC; in vec4 v_color; in vec3 v_surface;
      void main() {
        vec3 n = normalize(v_normalEC); vec3 eye = normalize(-v_positionEC);
        vec4 c = czm_gammaCorrect(v_color);
        float diffuse = 0.32 + 0.56 * max(dot(n, normalize(vec3(-0.4, 0.6, 0.8))), 0.0) + 0.20 * max(dot(n, normalize(vec3(0.7, -0.2, 0.4))), 0.0);
        vec3 refl = reflect(-eye, n);
        float skyFactor = clamp(refl.z * 0.5 + 0.5, 0.0, 1.0);
        vec3 iblSkyBounce = mix(vec3(0.32, 0.26, 0.21), vec3(0.58, 0.76, 0.96), skyFactor);
        float fresnel = ${f0} + (1.0 - ${f0}) * pow(1.0 - max(dot(n, eye), 0.0), 4.0);
        float shine = pow(max(dot(reflect(-normalize(vec3(-0.4, 0.6, 0.8)), n), eye), 0.0), ${shininess});
        float grain = fract(sin(dot(floor(v_surface*240.0),vec3(12.9898,78.233,45.164)))*43758.5453)-0.5;
        vec3 lit = mix(c.rgb * (diffuse + ${grainScale}), iblSkyBounce * mix(vec3(1.0), c.rgb, ${visualMetal ? "0.75" : "0.25"}), fresnel * ${iblWeight});
        out_FragColor = vec4(lit + vec3(shine * ${specWeight}), c.a);
      }`,
  });
}

function componentInstanceSignature(component: EditableModelComponent): string | null {
  if (component.universal) return nativeKey(component, "detailed") + "|" + component.material_family;
  const twSig = tempWorksGeometrySignature(component, "detailed");
  if (twSig) {
    return `${twSig}|${component.material_family || "steel"}`;
  }
  const siSig = specialInfraGeometrySignature(component, "detailed");
  if (siSig) {
    return `${siSig}|${component.material_family || "concrete"}`;
  }
  const trSig = transportGeometrySignature(component, "detailed");
  if (trSig) {
    return `${trSig}|${component.material_family || "concrete"}`;
  }
  const mepSig = mepGeometrySignature(component, "detailed");
  if (mepSig) {
    return `${mepSig}|${component.material_family || "steel"}`;
  }
  const archSig = archGeometrySignature(component, "detailed");
  if (archSig) {
    return `${archSig}|${component.material_family || "glazing"}`;
  }
  const strSig = structuralGeometrySignature(component, "detailed");
  if (strSig) {
    return `${strSig}|${component.material_family || "steel"}`;
  }
  const geoSig = geotechGeometrySignature(component, "detailed");
  if (geoSig) {
    return `${geoSig}|${component.material_family || "concrete"}`;
  }
  const detSig = detailingGeometrySignature(component, "detailed");
  if (detSig) {
    return `${detSig}|${component.material_family || "rebar"}`;
  }
  const hwSig = hardwareGeometrySignature(component, "detailed");
  if (hwSig) {
    return `${hwSig}|${component.material_family || "steel"}`;
  }
  if (
    Array.isArray(component.metadata?.batched_segments) ||
    Array.isArray(component.metadata?.segments)
  ) {
    return null;
  }
  const g = component.geometry;
  const layerGroup = component.layer_group || component.category;
  const mat = component.material_family || "concrete";
  if (g.kind === "box") {
    const sx = g.size[0], sy = g.size[1], sz = g.height_m ?? g.size[2];
    return `${layerGroup}|box|${sx.toFixed(3)}x${sy.toFixed(3)}x${sz.toFixed(3)}|${mat}`;
  }
  if (g.kind === "cylinder" || g.kind === "sweep") {
    const dx = g.end[0] - g.start[0], dy = g.end[1] - g.start[1], dz = g.end[2] - g.start[2];
    const len = Math.sqrt(dx * dx + dy * dy + dz * dz);
    return `${layerGroup}|cyl|${len.toFixed(3)}x${g.radius_m.toFixed(3)}|${mat}`;
  }
  return null;
}

function buildLocalCesiumGeometry(
  Cesium: typeof CesiumTypes,
  mesh: THREE.Mesh<THREE.BufferGeometry>,
) {
  const sourcePositions = mesh.geometry.getAttribute("position");
  const sourceNormals = mesh.geometry.getAttribute("normal");
  const positions = new Float64Array(sourcePositions.count * 3);
  const normals = new Float32Array(sourceNormals.count * 3);
  const surfacePositions = new Float32Array(sourcePositions.count * 3);
  for (let i = 0; i < sourcePositions.count; i++) {
    const x = sourcePositions.getX(i);
    const y = sourcePositions.getY(i);
    const z = sourcePositions.getZ(i);
    positions.set([x, y, z], i * 3);
    surfacePositions.set([x, y, z], i * 3);
    normals.set([sourceNormals.getX(i), sourceNormals.getY(i), sourceNormals.getZ(i)], i * 3);
  }
  const sphere = Cesium.BoundingSphere.fromVertices(positions);
  return new Cesium.Geometry({
    attributes: Object.assign(new Cesium.GeometryAttributes(), {
      position: new Cesium.GeometryAttribute({ componentDatatype: Cesium.ComponentDatatype.DOUBLE, componentsPerAttribute: 3, values: positions }),
      surfacePosition: new Cesium.GeometryAttribute({ componentDatatype: Cesium.ComponentDatatype.FLOAT, componentsPerAttribute: 3, values: surfacePositions }),
      normal: new Cesium.GeometryAttribute({ componentDatatype: Cesium.ComponentDatatype.FLOAT, componentsPerAttribute: 3, values: normals }),
    }),
    indices: new Uint32Array(mesh.geometry.index?.array ?? Array.from({ length: sourcePositions.count }, (_, i) => i)),
    primitiveType: Cesium.PrimitiveType.TRIANGLES,
    boundingSphere: sphere,
  });
}

function toCesiumMatrix4(Cesium: typeof CesiumTypes, m: THREE.Matrix4) {
  const e = m.elements;
  return new Cesium.Matrix4(
    e[0], e[4], e[8], e[12],
    e[1], e[5], e[9], e[13],
    e[2], e[6], e[10], e[14],
    e[3], e[7], e[11], e[15],
  );
}

/** Single-draw-call instanced contextual site trees along road/bridge embankments. */
export function buildInstancedSiteTrees(
  Cesium: typeof CesiumTypes,
  originLng: number,
  originLat: number,
  elevationM: number,
  radiusM = 55,
  count = 16,
) {
  const enu = Cesium.Transforms.eastNorthUpToFixedFrame(
    Cesium.Cartesian3.fromDegrees(originLng, originLat, elevationM),
  );
  const cone = new THREE.ConeGeometry(2.2, 6.5, 8);
  cone.rotateX(Math.PI / 2);
  cone.translate(0, 0, 5.2);
  const dummyMesh = new THREE.Mesh(cone);
  const unitGeometry = buildLocalCesiumGeometry(Cesium, dummyMesh);
  cone.dispose();

  const instances: CesiumTypes.GeometryInstance[] = [];
  for (let i = 0; i < count; i++) {
    const angle = (i / count) * Math.PI * 2;
    const dist = radiusM + (i % 3) * 6;
    const lx = Math.cos(angle) * dist;
    const ly = Math.sin(angle) * dist;
    const scale = 0.85 + (i % 4) * 0.12;
    const localMat = new THREE.Matrix4().makeTranslation(lx, ly, 0).scale(new THREE.Vector3(scale, scale, scale));
    const worldMat = Cesium.Matrix4.multiply(enu, toCesiumMatrix4(Cesium, localMat), new Cesium.Matrix4());
    const shade = Cesium.Color.fromCssColorString(i % 2 === 0 ? "#2d6a4f" : "#40916c");
    instances.push(
      new Cesium.GeometryInstance({
        geometry: unitGeometry,
        modelMatrix: worldMat,
        attributes: { color: Cesium.ColorGeometryInstanceAttribute.fromColor(shade) },
      }),
    );
  }

  return new Cesium.Primitive({
    geometryInstances: instances,
    appearance: createComponentShaderAppearance(Cesium, false, false, false),
    shadows: Cesium.ShadowMode.ENABLED,
    asynchronous: false,
  });
}

/** Use the same primitive meshes as the grid, including tilted/scaled cylinders. */
export function buildSandboxMapPrimitives(
  Cesium: typeof CesiumTypes,
  entities: CesiumTypes.EntityCollection,
  doc: EditableModelDocument,
  selected: string[],
  ground: number,
  clip?: AnalysisClip,
  ghost = false,
  displayOpacity: Record<string, number> = {},
  xrayMode: XrayMode = "off",
  sim4dPhase: number | null = null,
) {
  const enu = Cesium.Transforms.eastNorthUpToFixedFrame(Cesium.Cartesian3.fromDegrees(doc.origin.lng, doc.origin.lat, ground + doc.origin.elevation_m));
  const heading = new THREE.Matrix4().makeRotationZ(THREE.MathUtils.degToRad(doc.origin.heading_deg));
  const collection = new Cesium.PrimitiveCollection();
  const spheres: CesiumTypes.BoundingSphere[] = [];
  const planes = clip ? clipPlanes(clip) : [];

  const storeState = useProjectStore.getState();
  const clashFocus = !ghost ? storeState.activeClashFocus : null;
  const renderComponents =
    !ghost && storeState.federatedComponents.length > 0
      ? [
          ...doc.components,
          ...storeState.federatedComponents.filter(
            (fc) => !doc.components.some((dc) => dc.id === fc.id),
          ),
        ]
      : doc.components;

  // Identify repeated identical-geometry groups (count >= 4, or >= 2 for universal) for single-draw-call GPU instancing
  const detailMode = storeState.renderResolution === "simplified" ? "simplified" : "detailed";
  const signatureCounts = new Map<string, number>();
  if (!ghost && planes.length === 0) {
    for (const component of renderComponents) {
      if (!isComponentDisplayVisible(component, storeState.componentVisibilityOverrides, storeState.hiddenComponentIds) || component.geometry.kind === "asset_instance") continue;
      const tierIndex = ENGINEERING_TIER_ORDER.indexOf(classifyComponentTier(component)) + 1;
      if (typeof sim4dPhase === "number" && tierIndex > sim4dPhase) continue;
      const sig = componentInstanceSignature(component);
      if (sig) signatureCounts.set(sig, (signatureCounts.get(sig) ?? 0) + 1);
    }
  }

  type InstancedGroupBucket = {
    unitGeometry: CesiumTypes.Geometry;
    instances: CesiumTypes.GeometryInstance[];
    visualMetal: boolean;
    visualGlazed: boolean;
    translucent: boolean;
  };
  const instancedBuckets = new Map<string, InstancedGroupBucket>();

  const safeCssColor = (raw: unknown, fallback = "#64748b") => {
    const candidate = typeof raw === "string" && raw.trim().length > 0 ? raw.trim() : fallback;
    try {
      return Cesium.Color.fromCssColorString(candidate) ?? Cesium.Color.fromCssColorString(fallback);
    } catch {
      return Cesium.Color.fromCssColorString(fallback);
    }
  };

  for (const component of renderComponents) {
    if (!isComponentDisplayVisible(component, storeState.componentVisibilityOverrides, storeState.hiddenComponentIds) || component.geometry?.kind === "asset_instance") continue;
    let object: THREE.Group | null = null;
    try {
    const tierIndex = ENGINEERING_TIER_ORDER.indexOf(classifyComponentTier(component)) + 1;
    if (typeof sim4dPhase === "number" && tierIndex > sim4dPhase) continue;
    const isActive4dFront = typeof sim4dPhase === "number" && tierIndex === sim4dPhase;
    object = componentObject(component, { detail: detailMode });
    object.updateMatrixWorld(true);
    const mesh = object.children[0] as THREE.Mesh<THREE.BufferGeometry>;
    if (!mesh || !mesh.geometry || !mesh.geometry.getAttribute("position")) {
      releaseComponentObject(object);
      object = null;
      continue;
    }
    const finish = displayMaterial(component);
    const catLower = (component.category || "").toLowerCase();
    const visualMetal =
      /Steel|Connection|Stair|zinc/i.test(finish.finish) ||
      /truss|cable|steel|bearing|railing|lighting|gusset|base_plate|bolt|fastener|shear_stud|cladding|roofing/.test(catLower) ||
      Boolean(component.metadata?.steel_profile);
    const visualGlazed = /glaz|curtain|glass|skylight|window/.test(catLower) || component.material_family === "glass" || /glazing/i.test(finish.finish);
    const isClashA =
      !!clashFocus &&
      (component.id === clashFocus.componentAId || component.name === clashFocus.componentAId);
    const isClashB =
      !!clashFocus &&
      !isClashA &&
      (component.id === clashFocus.componentBId || component.name === clashFocus.componentBId);
    const heatmapActive = (storeState.utilizationHeatmapEnabled || storeState.heatmapMode) && !clashFocus;
    const resolvedDcr = heatmapActive
      ? resolveComponentDcr(component, storeState.componentUtilizations)
      : null;
    const baseHex = ghost
      ? "#8ca79f"
      : isClashA
        ? "#EF4444"
        : isClashB
          ? "#F59E0B"
          : resolvedDcr !== null
            ? (storeState.utilizationHeatmapEnabled
                ? dcrHeatmapHex(resolvedDcr)
                : utilizationHeatmapHex(resolvedDcr))
            : component.metadata?.source === "assistant_supervised_primitive"
              ? "#E879F9"
              : finish.color;
    const base = safeCssColor(baseHex, "#64748b");
    const baseDisplayAlpha = resolveComponentDisplayAlpha(component, ghost, xrayMode, displayOpacity, storeState.groundOpacity);
    const materialOpacity = !ghost && !clashFocus && !heatmapActive && typeof finish.opacity === "number" && finish.opacity > 0 && finish.opacity < 1
      ? finish.opacity
      : 1.0;
    const rawAlpha = clashFocus
      ? isClashA || isClashB
        ? 1.0
        : 0.12
      : heatmapActive && resolvedDcr === null && (ENVELOPE_LAYERS.has(catLower) || component.structural_tier === "outer_envelope_finishes")
        ? 0.18
        : Math.min(baseDisplayAlpha, materialOpacity);
    const alpha = isActive4dFront && !clashFocus ? Math.min(rawAlpha, 0.92) : rawAlpha;
    const activeBase = isActive4dFront && !clashFocus
      ? Cesium.Color.lerp(base, safeCssColor("#f59e0b"), 0.28, new Cesium.Color())
      : base;
    const color = (selected.includes(component.id) && !ghost && !clashFocus ? Cesium.Color.lerp(activeBase, safeCssColor("#74b7dc"), 0.10, new Cesium.Color()) : activeBase).withAlpha(alpha);

    if (!ghost && planes.length === 0 && mesh instanceof THREE.InstancedMesh && mesh.count >= 2) {
      const unitGeometry = buildLocalCesiumGeometry(Cesium, mesh);
      const bucketKey = `subinst:${component.id}|alpha:${alpha < 1 ? "t" : "o"}`;
      let bucket = instancedBuckets.get(bucketKey);
      if (!bucket) {
        bucket = {
          unitGeometry,
          instances: [],
          visualMetal,
          visualGlazed,
          translucent: alpha < 1,
        };
        instancedBuckets.set(bucketKey, bucket);
      }
      const sourcePositions = mesh.geometry.getAttribute("position");
      const localExtents = [Infinity, Infinity, Infinity, -Infinity, -Infinity, -Infinity];
      const pt = new THREE.Vector3();
      const instMat = new THREE.Matrix4();
      const firstWorldMat = heading.clone().multiply(mesh.matrixWorld);
      let firstCenter = new Cesium.Cartesian3();
      for (let idx = 0; idx < mesh.count; idx++) {
        mesh.getMatrixAt(idx, instMat);
        const local = firstWorldMat.clone().multiply(instMat);
        const localCesiumMat = toCesiumMatrix4(Cesium, local);
        const modelMatrix = Cesium.Matrix4.multiply(enu, localCesiumMat, new Cesium.Matrix4());
        if (idx === 0) firstCenter = Cesium.Matrix4.getTranslation(modelMatrix, new Cesium.Cartesian3());
        for (let i = 0; i < sourcePositions.count; i++) {
          pt.fromBufferAttribute(sourcePositions, i).applyMatrix4(local);
          localExtents[0] = Math.min(localExtents[0], pt.x); localExtents[3] = Math.max(localExtents[3], pt.x);
          localExtents[1] = Math.min(localExtents[1], pt.y); localExtents[4] = Math.max(localExtents[4], pt.y);
          localExtents[2] = Math.min(localExtents[2], pt.z); localExtents[5] = Math.max(localExtents[5], pt.z);
        }
        bucket.instances.push(
          new Cesium.GeometryInstance({
            geometry: bucket.unitGeometry,
            modelMatrix,
            id: `editable:${component.id}:inst:${idx}`,
            attributes: { color: Cesium.ColorGeometryInstanceAttribute.fromColor(color) },
          }),
        );
      }
      const previewCorners = Array.from({ length: 8 }, (_, index) => {
        const p = [0, 1, 2].map((a) => localExtents[a + ((index >> a) & 1) * 3]);
        const v = Cesium.Matrix4.multiplyByPoint(enu, new Cesium.Cartesian3(...(p as [number, number, number])), new Cesium.Cartesian3());
        return [v.x, v.y, v.z];
      });
      const radius = Math.max(0.12, Math.hypot(localExtents[3] - localExtents[0], localExtents[4] - localExtents[1], localExtents[5] - localExtents[2]) * 0.5);
      const sphere = new Cesium.BoundingSphere(firstCenter, radius);
      spheres.push(sphere);
      const entity = entities.add({
        show: true,
        id: `editable:${component.id}`,
        name: componentDisplayName(component),
        position: sphere.center,
        properties: { editableComponentId: component.id, previewRadiusM: sphere.radius, previewCorners, structuralPresentation: false, layer: component.category, objectType: component.geometry.kind, instancedGroup: `subinst:${component.id}` },
      });
      for (const gi of bucket.instances) {
        gi.id = entity;
      }
      releaseComponentObject(object);
      continue;
    }

    const sig = !ghost && planes.length === 0 && !selected.includes(component.id) && !isClashA && !isClashB && resolvedDcr === null
      ? componentInstanceSignature(component)
      : null;
    const minInstanceCount = component.universal ? 2 : 4;
    if (sig && (signatureCounts.get(sig) ?? 0) >= minInstanceCount) {
      const local = heading.clone().multiply(mesh.matrixWorld);
      const localCesiumMat = toCesiumMatrix4(Cesium, local);
      const modelMatrix = Cesium.Matrix4.multiply(enu, localCesiumMat, new Cesium.Matrix4());
      const sourcePositions = mesh.geometry.getAttribute("position");
      const localExtents = [Infinity, Infinity, Infinity, -Infinity, -Infinity, -Infinity];
      const pt = new THREE.Vector3();
      for (let i = 0; i < sourcePositions.count; i++) {
        pt.fromBufferAttribute(sourcePositions, i).applyMatrix4(local);
        localExtents[0] = Math.min(localExtents[0], pt.x); localExtents[3] = Math.max(localExtents[3], pt.x);
        localExtents[1] = Math.min(localExtents[1], pt.y); localExtents[4] = Math.max(localExtents[4], pt.y);
        localExtents[2] = Math.min(localExtents[2], pt.z); localExtents[5] = Math.max(localExtents[5], pt.z);
      }
      const previewCorners = Array.from({ length: 8 }, (_, index) => {
        const p = [0, 1, 2].map((a) => localExtents[a + ((index >> a) & 1) * 3]);
        const v = Cesium.Matrix4.multiplyByPoint(enu, new Cesium.Cartesian3(...(p as [number, number, number])), new Cesium.Cartesian3());
        return [v.x, v.y, v.z];
      });
      const center = Cesium.Matrix4.getTranslation(modelMatrix, new Cesium.Cartesian3());
      const radius = Math.max(component.universal ? 0.12 : 0.5, Math.hypot(localExtents[3] - localExtents[0], localExtents[4] - localExtents[1], localExtents[5] - localExtents[2]) * 0.5);
      const sphere = new Cesium.BoundingSphere(center, radius);
      spheres.push(sphere);

      const entity = entities.add({
        show: true,
        id: `editable:${component.id}`,
        name: componentDisplayName(component),
        position: sphere.center,
        properties: { editableComponentId: component.id, previewRadiusM: sphere.radius, previewCorners, structuralPresentation: /column|beam|slab|foundation|footing|stair|brac|brace|plate|connection/.test(componentRole(component)), layer: component.category, objectType: component.geometry.kind, instancedGroup: sig },
      });

      const bucketKey = `${sig}|alpha:${alpha < 1 ? "t" : "o"}`;
      let bucket = instancedBuckets.get(bucketKey);
      if (!bucket) {
        bucket = {
          unitGeometry: buildLocalCesiumGeometry(Cesium, mesh),
          instances: [],
          visualMetal,
          visualGlazed,
          translucent: alpha < 1,
        };
        instancedBuckets.set(bucketKey, bucket);
      }
      bucket.instances.push(
        new Cesium.GeometryInstance({
          geometry: bucket.unitGeometry,
          modelMatrix,
          id: entity,
          attributes: { color: Cesium.ColorGeometryInstanceAttribute.fromColor(color) },
        }),
      );
      releaseComponentObject(object);
      continue;
    }

    let fullyClipped = false;
    if (planes.length) {
      const original = mesh.geometry;
      const clipped = clipGeometry(original,mesh.matrixWorld,planes);
      fullyClipped = clipped.getAttribute("position").count === 0;
      if (fullyClipped) clipped.dispose();
      else { mesh.geometry = clipped; if (!original.userData?.sharedHardware) original.dispose(); mesh.matrixWorld.identity(); }
    }
    const local = heading.clone().multiply(mesh.matrixWorld);
    const normalsMatrix = new THREE.Matrix3().getNormalMatrix(local);
    const sourcePositions = mesh.geometry.getAttribute("position");
    const sourceNormals = mesh.geometry.getAttribute("normal");
    const positions = new Float64Array(sourcePositions.count * 3);
    const normals = new Float32Array(sourceNormals.count * 3);
    const surfacePositions = new Float32Array(sourcePositions.count * 3);
    const point = new THREE.Vector3();
    const normal = new THREE.Vector3();
    for (let i = 0; i < sourcePositions.count; i++) {
      point.fromBufferAttribute(sourcePositions, i).applyMatrix4(local);
      surfacePositions.set([point.x,point.y,point.z],i*3);
      const world = Cesium.Matrix4.multiplyByPoint(enu, new Cesium.Cartesian3(point.x, point.y, point.z), new Cesium.Cartesian3());
      positions.set([world.x, world.y, world.z], i * 3);
      normal.fromBufferAttribute(sourceNormals, i).applyMatrix3(normalsMatrix).normalize();
      const worldNormal = Cesium.Matrix4.multiplyByPointAsVector(enu, new Cesium.Cartesian3(normal.x, normal.y, normal.z), new Cesium.Cartesian3());
      normals.set([worldNormal.x, worldNormal.y, worldNormal.z], i * 3);
    }
    const sphere = Cesium.BoundingSphere.fromVertices(positions);
    // Tight component bounds in ENU, not an expanded Earth-fixed axis-aligned box.
    const localExtents=[Infinity,Infinity,Infinity,-Infinity,-Infinity,-Infinity];
    for(let i=0;i<surfacePositions.length;i+=3)for(let a=0;a<3;a++){localExtents[a]=Math.min(localExtents[a],surfacePositions[i+a]);localExtents[a+3]=Math.max(localExtents[a+3],surfacePositions[i+a]);}
    const previewCorners=Array.from({length:8},(_,index)=>{const p=[0,1,2].map(a=>localExtents[a+((index>>a)&1)*3]);const v=Cesium.Matrix4.multiplyByPoint(enu,new Cesium.Cartesian3(...p as [number,number,number]),new Cesium.Cartesian3());return [v.x,v.y,v.z];});
    if (!fullyClipped) spheres.push(sphere);
    const entity = entities.add({
      show: !fullyClipped, id: `editable:${component.id}`, name: componentDisplayName(component), position: sphere.center,
      properties: { ...(ghost ? { referenceRevisionComponentId: component.id } : { editableComponentId: component.id }), previewRadiusM: sphere.radius, previewCorners, structuralPresentation: /column|beam|slab|foundation|footing|stair|brac|brace|plate|connection/.test(componentRole(component)), layer: component.category, objectType: component.geometry.kind },

    });
    const geometry = new Cesium.Geometry({
      attributes: Object.assign(new Cesium.GeometryAttributes(), {
        position: new Cesium.GeometryAttribute({ componentDatatype: Cesium.ComponentDatatype.DOUBLE, componentsPerAttribute: 3, values: positions }),
        surfacePosition: new Cesium.GeometryAttribute({componentDatatype:Cesium.ComponentDatatype.FLOAT,componentsPerAttribute:3,values:surfacePositions}),
        normal: new Cesium.GeometryAttribute({ componentDatatype: Cesium.ComponentDatatype.FLOAT, componentsPerAttribute: 3, values: normals }),
      }),
      indices: new Uint32Array(mesh.geometry.index?.array ?? Array.from({ length: sourcePositions.count }, (_, i) => i)),
      primitiveType: Cesium.PrimitiveType.TRIANGLES, boundingSphere: sphere,
    });
    const solid = collection.add(new Cesium.Primitive({
      show: !fullyClipped,
      geometryInstances: new Cesium.GeometryInstance({ geometry, id: entity, attributes: { color: Cesium.ColorGeometryInstanceAttribute.fromColor(color) } }),
      appearance: createComponentShaderAppearance(Cesium, alpha < 1, visualMetal, visualGlazed),
      shadows: ghost ? Cesium.ShadowMode.DISABLED : Cesium.ShadowMode.ENABLED,
      asynchronous: false,
    }));
    solid.componentId = component.id;
    // Real silhouette edges from the existing mesh; identity and picking remain on the solid.
    // Skip expensive edge-loop generation on internal batched detail layers (rebar_cages/pt_ducts/gusset_plates),
    // micro-hardware, instanced elements, or simplified viewport resolution to maintain 60 FPS.
    const isInstancedOrMicro =
      object.children.some((c) => c instanceof THREE.InstancedMesh) ||
      Boolean(component.universal?.identity?.catalog_id?.startsWith("hw.")) ||
      /bolt|fastener|nut|washer|anchor|rivet|screw|nail|stud|coupler/i.test(component.category || "") ||
      detailMode === "simplified";
    const skipEdges =
      component.structural_tier === "internal_structural_detail" ||
      INTERNAL_LAYERS.has(component.category.toLowerCase()) ||
      Array.isArray(component.metadata?.batched_segments) ||
      isInstancedOrMicro;
    if (!ghost && !fullyClipped && !skipEdges) {
      const edges = new THREE.EdgesGeometry(mesh.geometry, 30);
      const vertices = edges.getAttribute("position");
      const edgeColor = safeCssColor(selected.includes(component.id) ? "#6ce8ff" : (visualMetal ? "#20303d" : "#5e605b"));
      for (let i = 0; i < vertices.count; i += 2) {
        const worldPoints = [i, i + 1].map(index => {
          const p = new THREE.Vector3().fromBufferAttribute(vertices, index).applyMatrix4(local);
          return Cesium.Matrix4.multiplyByPoint(enu, new Cesium.Cartesian3(p.x, p.y, p.z), new Cesium.Cartesian3());
        });
        entities.add({ properties: { editableComponentId: component.id, transformEdge: true }, polyline: { positions: worldPoints, arcType: Cesium.ArcType.NONE, width: selected.includes(component.id) ? 2 : .65, material: edgeColor } });
      }
      edges.dispose();
    }
    releaseComponentObject(object);
    object = null;
    } catch (compErr) {
      if (object) {
        try {
          releaseComponentObject(object);
        } catch {
          // ignore cleanup failure on broken mesh
        }
        object = null;
      }
      console.warn(`[sandbox-cesium] Skipping malformed component ${component.id}:`, compErr);
    }
  }

  let instancedDrawCalls = 0;
  let instancedElementCount = 0;
  for (const bucket of instancedBuckets.values()) {
    collection.add(
      new Cesium.Primitive({
        geometryInstances: bucket.instances,
        appearance: createComponentShaderAppearance(
          Cesium,
          bucket.translucent,
          bucket.visualMetal,
          bucket.visualGlazed,
        ),
        shadows: Cesium.ShadowMode.ENABLED,
        asynchronous: false,
      }),
    );
    instancedDrawCalls += 1;
    instancedElementCount += bucket.instances.length;
  }

  const platform = !ghost && readPlatform(doc), members = platformMembers(doc);
  if (platform && members) {
    const deck=members[0], column=members[5];
    const base=column.transform.position[2]-(column.geometry.kind === "box" ? column.geometry.size[2]/2 : 0);
    const rotation=deck.transform.rotation_deg[2]*Math.PI/180;
    const world=(x:number,y:number,z:number)=>{
      const p=new THREE.Vector3(deck.transform.position[0]+x*Math.cos(rotation)-y*Math.sin(rotation),deck.transform.position[1]+x*Math.sin(rotation)+y*Math.cos(rotation),base+z).applyMatrix4(heading);
      return Cesium.Matrix4.multiplyByPoint(enu,new Cesium.Cartesian3(p.x,p.y,p.z),new Cesium.Cartesian3());
    };
    const {length:l,width:w,height:h}=platform;
    const dims: [string,number,[number,number,number],[number,number,number]][] = [
      ["Length",l,[-l/2,-w/2-0.45,h],[l/2,-w/2-0.45,h]],
      ["Width",w,[l/2+0.45,-w/2,h],[l/2+0.45,w/2,h]],
      ["Deck height",h,[-l/2-0.45,-w/2,0],[-l/2-0.45,-w/2,h]],
    ];
    for(const [name,value,a,b] of dims) entities.add({id:`platform-dimension:${name}`,position:world((a[0]+b[0])/2,(a[1]+b[1])/2,(a[2]+b[2])/2),
      polyline:{positions:[world(...a),world(...b)],width:2,material:Cesium.Color.fromCssColorString("#a9dcff"),depthFailMaterial:Cesium.Color.fromCssColorString("#a9dcff")},
      label:{text:`${name} ${Number(value.toFixed(3))} m`,font:"500 12px sans-serif",fillColor:Cesium.Color.WHITE,showBackground:true,backgroundColor:Cesium.Color.BLACK.withAlpha(0.8),pixelOffset:new Cesium.Cartesian2(name === "Width" ? 40 : name === "Deck height" ? -45 : 0,name === "Deck height" ? 12 : -16),distanceDisplayCondition:new Cesium.DistanceDisplayCondition(0,Math.max(l,w,h)*16),disableDepthTestDistance:Infinity}});
  }
  if (clashFocus) {
    const localPt = new THREE.Vector3(
      clashFocus.centroid[0],
      clashFocus.centroid[1],
      clashFocus.centroid[2],
    ).applyMatrix4(heading);
    const worldClashPt = Cesium.Matrix4.multiplyByPoint(
      enu,
      new Cesium.Cartesian3(localPt.x, localPt.y, localPt.z),
      new Cesium.Cartesian3(),
    );
    const penSuffix =
      typeof clashFocus.penetrationMm === "number" && clashFocus.penetrationMm > 0
        ? ` · ${clashFocus.penetrationMm.toFixed(1)} mm`
        : "";
    entities.add({
      id: `bim-clash-marker:${clashFocus.issueId}`,
      position: worldClashPt,
      point: {
        pixelSize: 13,
        color: Cesium.Color.fromCssColorString("#EF4444"),
        outlineColor: Cesium.Color.WHITE,
        outlineWidth: 2.5,
        disableDepthTestDistance: Number.POSITIVE_INFINITY,
      },
      label: {
        text: `${clashFocus.label || `CLASH #${clashFocus.issueId}`}${penSuffix}`,
        font: "600 12px sans-serif",
        fillColor: Cesium.Color.WHITE,
        showBackground: true,
        backgroundColor: Cesium.Color.fromCssColorString("#7F1D1D").withAlpha(0.9),
        pixelOffset: new Cesium.Cartesian2(0, -18),
        verticalOrigin: Cesium.VerticalOrigin.BOTTOM,
        disableDepthTestDistance: Number.POSITIVE_INFINITY,
      },
    });
  }

  return {
    collection,
    bounds: spheres.length ? Cesium.BoundingSphere.fromBoundingSpheres(spheres) : null,
    instancedDrawCalls,
    instancedElementCount,
  };
}
