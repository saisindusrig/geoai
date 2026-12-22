"use client";

import {
  BridgeStructure,
  BuildingStructure,
  damCurveZ,
  DamStructure,
  PipelineStructure,
  RoadStructure,
} from "./StructuralDetails";
import { SurveyControlPins } from "./bimPrimitives";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { Component, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { observeSceneContext } from "./sceneContext";
import { sceneOverlayVisibility } from "./sceneVisibility";
import * as THREE from "three";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import { SCENE, type TerrainPalette, type StructureFinish } from "./scene-theme";
import { terrainHeight as height, alignmentZ as route, bridgeGrade as deck, roadGrade, roadZ, smooth01 } from "./engineeringSite";


export type TerrainState = {
  stage: number;
  progress: number;
  system: number;
  topDown: boolean;
  terrain: boolean;
  contours?: boolean;
  structure: boolean;
  alignment: boolean;
  hydrology: boolean;
  paused: boolean;
  reduced: boolean;
  storytelling: boolean;
  structuralView: boolean;
  layerSpread?: number;
  activeTier?: number | null;
  assembledTiers?: readonly number[];
  workspaceOverview?: boolean;
  palette?: TerrainPalette;
  finish?: StructureFinish;
};

function ridgedElevation(x: number, z: number) {
  const r1 = 1 - Math.abs(Math.sin(x * 0.68 + z * 0.41) * Math.cos(z * 0.53 - x * 0.27));
  const r2 = 1 - Math.abs(Math.sin(x * 1.45 - z * 1.12));
  const gully = Math.abs(Math.sin(x * 0.92 + Math.cos(z * 0.75) * 1.3));
  return (r1 * 0.22 + r2 * 0.08) * (0.65 + 0.35 * gully);
}

export function fullTerrainHeight(x: number, z: number) {
  const baseH = height(x, z);
  const riverDist = Math.abs(x - Math.sin(z * 0.24) * 1.5);
  const riverClear = smooth01((riverDist - 1.6) / 1.4);
  const pipeClear = smooth01((Math.abs(z - route(x)) - 1.2) / 1.2);
  const roadClear = smooth01((Math.abs(z - roadZ(x)) - 1.1) / 1.1);
  const ridgeBoost = ridgedElevation(x, z) * riverClear * pipeClear * roadClear * smooth01((baseH - 0.55) / 1.1);
  return baseH + ridgeBoost;
}

function ribbon(points: THREE.Vector3[], width: number) {
  const positions: number[] = [];
  const uvs: number[] = [];
  const indices: number[] = [];
  points.forEach((p, i) => {
    const next = points[Math.min(i + 1, points.length - 1)];
    const prev = points[Math.max(i - 1, 0)];
    const tangent = next.clone().sub(prev).normalize();
    const side = new THREE.Vector3(-tangent.z, 0, tangent.x).normalize().multiplyScalar(width / 2);
    const a = p.clone().add(side);
    const b = p.clone().sub(side);
    positions.push(a.x, a.y, a.z, b.x, b.y, b.z);
    const u = i / Math.max(1, points.length - 1);
    uvs.push(u, 0, u, 1);
    if (i < points.length - 1) {
      const k = i * 2;
      indices.push(k, k + 2, k + 1, k + 1, k + 2, k + 3);
    }
  });
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  geometry.setAttribute("uv", new THREE.Float32BufferAttribute(uvs, 2));
  geometry.setIndex(indices);
  geometry.computeVertexNormals();
  return geometry;
}

/** Procedural studio/sky PMREM environment for crisp architectural CAD & BIM reflections. */
function StudioEnvironment() {
  const { gl } = useThree();
  const envRt = useMemo(() => {
    const pmrem = new THREE.PMREMGenerator(gl);
    const envScene = new RoomEnvironment();
    const rt = pmrem.fromScene(envScene, 0.04);
    envScene.dispose();
    pmrem.dispose();
    return rt;
  }, [gl]);
  useEffect(() => () => envRt.dispose(), [envRt]);
  return <primitive object={envRt.texture} attach="environment" />;
}

const SURVEY_TRAVERSE_A: [number, number][] = [
  [-2.6, 4.9],
  [-0.9, 3.6],
  [2.1, 3.1],
  [5.4, 4.2],
];

const SURVEY_TRAVERSE_B: [number, number][] = [
  [-7.8, -3.4],
  [-5.1, -2.5],
  [-2.4, -3.8],
];

function Landscape({ state: requestedState, pointer }: { state: TerrainState; pointer: React.RefObject<{ x: number; y: number }> }) {
  const { invalidate, size } = useThree();

  const ground = useRef<THREE.Mesh>(null);
  const groundShadow = useRef<THREE.Mesh>(null);
  const riverMesh = useRef<THREE.Mesh>(null);
  const riverShadow = useRef<THREE.Mesh>(null);
  const road = useRef<THREE.Group>(null);
  const bridge = useRef<THREE.Group>(null);
  const pipe = useRef<THREE.Group>(null);
  const dam = useRef<THREE.Group>(null);
  const reservoir = useRef<THREE.Group>(null);
  const building = useRef<THREE.Group>(null);
  const alignment = useRef<THREE.Mesh>(null);
  const alternatives = useRef<THREE.Group>(null);
  const boundary = useRef<THREE.Group>(null);
  const nodes = useRef<THREE.Group>(null);
  const settleUntil = useRef(0);
  const assemblyProgress = useRef(1);
  const ambientTime = useRef(0);
  const previousSystem = useRef<number | null>(null);
  const switchFade = useRef(1);
  const introStart = useRef<number | null>(null);
  const finalStart = useRef<number | null>(null);
  const lookAt = useRef(new THREE.Vector3(-5.0, 2.55, -0.15));
  const targetCamera = useMemo(() => new THREE.Vector3(), []);
  const targetLook = useMemo(() => new THREE.Vector3(), []);

  const resources = useMemo(() => {
    const geo = new THREE.PlaneGeometry(68, 46, 260, 260);
    geo.rotateX(-Math.PI / 2);
    const pos = geo.attributes.position;
    const bridgeHeights = new Float32Array(pos.count);
    const roadHeights = new Float32Array(pos.count);
    const damHeights = new Float32Array(pos.count);
    for (let i = 0; i < pos.count; i++) {
      const x = pos.getX(i);
      const z = pos.getZ(i);
      const baseOriginal = fullTerrainHeight(x, z);
      const riverDist = Math.abs(x - Math.sin(z * 0.24) * 1.5);
      // Carve a clean submerged riverbed channel beneath the river water surface (y = 0.20) so water never z-fights
      const riverbedCarve = (1 - smooth01((riverDist - 0.72) / 0.85)) * 0.26;
      const original = baseOriginal - riverbedCarve;

      const blend =
        Math.abs(x) > 12.2 && Math.abs(x) < 27
          ? (1 - smooth01((Math.abs(z - route(x)) - 0.62) / 1.65)) * (1 - smooth01(Math.abs(x) - 25.5))
          : 0;
      const roadDistance = Math.abs(z - roadZ(x));
      const earthworkWidth = 0.78 + Math.abs(roadGrade(x) - original) * 1.5;
      const roadRiverClear = smooth01((riverDist - 4.4) / 0.9);
      const roadBlend =
        (1 - smooth01((roadDistance - 0.68) / Math.max(0.2, earthworkWidth - 0.68))) *
        (1 - smooth01(Math.abs(x) - 25.5)) *
        roadRiverClear;

      // Clean downstream tailrace & stilling basin grading for Dam view (prevents terrain mound clipping the powerhouse/basin)
      const damBasinMask =
        (1 - smooth01((Math.abs(x + 1.2) - 4.2) / 2.2)) *
        (1 - smooth01((Math.abs(z + 2.4) - 1.8) / 1.8));
      const damBasin = THREE.MathUtils.lerp(original, Math.min(original, 0.04), damBasinMask);
      // Trim the rock along the crest so the roadway meets both banks without disappearing into them.
      const crestCutMask =
        (1 - smooth01((Math.abs(x) - 8.5) / 1.6)) *
        (1 - smooth01((Math.abs(z - damCurveZ(x)) - 0.72) / 1.15));
      const crestGrade = THREE.MathUtils.lerp(2.43, 2.67, smooth01((Math.abs(x) - 8.1) / 1.25));

      pos.setY(i, original);
      bridgeHeights[i] = THREE.MathUtils.lerp(original, deck(x) - 0.08, blend);
      roadHeights[i] = THREE.MathUtils.lerp(original, roadGrade(x) - 0.14, roadBlend);
      damHeights[i] = THREE.MathUtils.lerp(damBasin, Math.min(damBasin, crestGrade), crestCutMask);
    }
    geo.setAttribute("aBridgeY", new THREE.BufferAttribute(bridgeHeights, 1));
    geo.setAttribute("aRoadY", new THREE.BufferAttribute(roadHeights, 1));
    geo.setAttribute("aDamY", new THREE.BufferAttribute(damHeights, 1));
    geo.computeVertexNormals();

    const points = (kind: string, offset = 0) =>
      Array.from({ length: 180 }, (_, i) => {
        const span = kind === "bridge" || kind === "road" ? 52 : 34;
        const x = -span / 2 + (i * span) / 179;
        const z = kind === "road" ? roadZ(x) : route(x, offset);
        return new THREE.Vector3(
          x,
          kind === "bridge" ? deck(x) : kind === "road" ? roadGrade(x) : height(x, z) + 0.16,
          z
        );
      });

    const river = ribbon(
      Array.from({ length: 180 }, (_, i) => {
        const z = -20 + (i * 40) / 179;
        return new THREE.Vector3(Math.sin(z * 0.24) * 1.5, 0.2, z);
      }),
      2.35
    );

    const line = ribbon(points("bridge"), 0.014);
    const alt = [ribbon(points("pipe", 2.5), 0.025), ribbon(points("pipe", -2.7), 0.025)];
    // Upstream reservoir surface for Dam view
    const shores = [-1, 1].map((direction) =>
      Array.from({ length: 140 }, (_, i) => {
        const z = 0.32 + (i * 17) / 139;
        let x = Math.sin(z * 0.24) * 1.5;
        for (let step = 0; step < 230 && height(x, z) < 2.08; step++) x += direction * 0.04;
        return new THREE.Vector3(x, 2.1, z);
      })
    );
    const waterVertices: number[] = [];
    const waterIndices: number[] = [];
    const waterUvs: number[] = [];
    shores[0].forEach((p, i) => {
      waterVertices.push(p.x, 2.08, p.z, shores[1][i].x, 2.08, p.z);
      const u = i / 139;
      waterUvs.push(u, 0, u, 1);
      if (i < 139) {
        const k = i * 2;
        waterIndices.push(k, k + 2, k + 1, k + 1, k + 2, k + 3);
      }
    });
    const reservoir = new THREE.BufferGeometry();
    reservoir.setAttribute("position", new THREE.Float32BufferAttribute(waterVertices, 3));
    reservoir.setAttribute("uv", new THREE.Float32BufferAttribute(waterUvs, 2));
    reservoir.setIndex(waterIndices);
    reservoir.computeVertexNormals();
    const waterBoundary = shores.map((pts) => ribbon(pts, 0.025));

    const edgePoints: THREE.Vector3[] = [];
    const corners = [
      [-11, -8],
      [11, -8],
      [11, 8],
      [-11, 8],
      [-11, -8],
    ];
    for (let c = 0; c < 4; c++) {
      for (let n = 0; n < 40; n++) {
        const x = THREE.MathUtils.lerp(corners[c][0], corners[c + 1][0], n / 40);
        const z = THREE.MathUtils.lerp(corners[c][1], corners[c + 1][1], n / 40);
        edgePoints.push(new THREE.Vector3(x, height(x, z) + 0.045, z));
      }
    }
    edgePoints.push(edgePoints[0]);
    const edge = ribbon(edgePoints, 0.035);

    // Architectural White BIM Topographic Terrain Shader:
    // Crisp 3-tier emerald-teal contours, procedural TIN survey mesh, geotechnical excavation pit strata & displaced slope hillshading
    const sharedTerrainUniforms = {
      uRoad: { value: 0 },
      uBridge: { value: 0 },
      uDam: { value: 0 },
      uSocket: { value: new THREE.Vector4(-4.2, route(-4.2), 2.15, height(-4.2, route(-4.2)) - 1.56) },
      uSocketMix: { value: 1 },
    };

    const mat = new THREE.ShaderMaterial({
      uniforms: {
        ...sharedTerrainUniforms,
        uTopo: { value: 0.75 },
        uContours: { value: 1 },
        uTopDown: { value: 0 },
        uReveal: { value: 1 },
        uMap: { value: 0 },
        uData: { value: 0 },
        uPaper: { value: new THREE.Color(SCENE.paper) },
        uValley: { value: new THREE.Color("#ebf3f7") },
        uSlope: { value: new THREE.Color("#dce8ef") },
        uPitWall: { value: new THREE.Color("#d2e2e8") },
        uContourMajor: { value: new THREE.Color(SCENE.contour) },
        uContourMinor: { value: new THREE.Color(SCENE.contourMinor) },
        uTinColor: { value: new THREE.Color(SCENE.tinMesh) },
      },
      vertexShader: `
        attribute float aBridgeY;
        attribute float aRoadY;
        attribute float aDamY;
        uniform float uRoad;
        uniform float uBridge;
        uniform float uDam;
        uniform vec4 uSocket;
        uniform float uSocketMix;
        varying vec3 vP;
        varying vec3 vN;
        varying float vDistance;
        varying float vSockMask;
        varying float vGraded;
        void main() {
          vP = position;
          float yBridge = mix(position.y, aBridgeY, uBridge);
          float yRoad = mix(yBridge, aRoadY, uRoad);
          vP.y = mix(yRoad, aDamY, uDam);
          vGraded = clamp(abs(vP.y - position.y) * 2.4, 0.0, 1.0);
          float sockDist = length((vP.xz - uSocket.xy) * vec2(1.0, 0.84));
          float sockMask = (1.0 - smoothstep(uSocket.z * 0.58, uSocket.z, sockDist)) * uSocketMix;
          vP.y = mix(vP.y, min(vP.y, uSocket.w), sockMask);
          vSockMask = sockMask;
          vN = normal;
          vec4 eye = modelViewMatrix * vec4(vP, 1.0);
          vDistance = length(eye.xyz);
          gl_Position = projectionMatrix * eye;
        }`,
      fragmentShader: `
        varying vec3 vP;
        varying vec3 vN;
        varying float vDistance;
        varying float vSockMask;
        varying float vGraded;
        uniform float uTopo;
        uniform float uContours;
        uniform float uTopDown;
        uniform float uReveal;
        uniform float uData;
        uniform vec3 uPaper;
        uniform vec3 uValley;
        uniform vec3 uSlope;
        uniform vec3 uPitWall;
        uniform vec3 uContourMajor;
        uniform vec3 uContourMinor;
        uniform vec3 uTinColor;

        float gridLine(float coord, float widthScale) {
          float d = abs(fract(coord - 0.5) - 0.5);
          float w = max(0.0025, fwidth(coord) * widthScale);
          return 1.0 - smoothstep(w * 0.15, w, d);
        }

        float softHalo(float coord, float blurWidth) {
          float d = abs(fract(coord - 0.5) - 0.5);
          float w = max(blurWidth, fwidth(coord) * 4.5);
          return 1.0 - smoothstep(0.0, w, d);
        }

        void main() {
          // Recompute accurate displaced surface normal for excavation pit walls & cut/fill slopes
          vec3 geoN = normalize(cross(dFdx(vP), dFdy(vP)));
          if (geoN.y < 0.0) geoN = -geoN;
          vec3 N = normalize(mix(normalize(vN), geoN, clamp(vSockMask * 0.95 + vGraded * 0.65, 0.0, 1.0)));
          vec3 softN = normalize(mix(N, vec3(0.0, 1.0, 0.0), 0.10));
          float slope = 1.0 - clamp(softN.y, 0.0, 1.0);

          // Crisp architectural relief shading
          vec3 lightDir = normalize(vec3(-0.62, 0.72, 0.34));
          float ndl = clamp(dot(softN, lightDir), 0.0, 1.0);
          vec3 base = mix(uValley, uPaper, smoothstep(0.28, 2.55, vP.y) * 0.62 + ndl * 0.38);
          base = mix(base, uSlope, smoothstep(0.14, 0.62, slope) * 0.42);

          // Geotechnical excavation pit shading & crisp soil/bedrock bench lines
          float pitWallBand = smoothstep(0.05, 0.35, vSockMask) * (1.0 - smoothstep(0.75, 0.98, vSockMask));
          float pitFloor = smoothstep(0.78, 0.96, vSockMask);
          base = mix(base, uPitWall, pitWallBand * 0.48 + pitFloor * 0.28);
          float pitStrata = gridLine(vP.y * 5.2, 1.55) * pitWallBand;
          base = mix(base, uContourMajor, pitStrata * 0.26 * uContours);

          // Crisp 3-tier emerald-teal topographic contours with minimal halo
          float microLine = gridLine(vP.y * 7.2, 1.35);
          float minorLine = gridLine(vP.y * 3.6, 1.55);
          float minorHalo = softHalo(vP.y * 3.6, 0.045);
          float majorLine = gridLine(vP.y * 1.2, 1.85);
          float majorHalo = softHalo(vP.y * 1.2, 0.06);
          float contourDistFade = 1.0 - smoothstep(28.0, 48.0, vDistance) * 0.42;
          float contourBoost = (1.0 + uTopDown * 0.28) * contourDistFade * uContours;

          base = mix(base, uContourMinor, microLine * smoothstep(0.18, 0.52, slope) * 0.16 * contourBoost);
          base = mix(base, uContourMinor, minorHalo * 0.03 * contourBoost);
          base = mix(base, uContourMinor, minorLine * (0.34 + uTopo * 0.14) * contourBoost);
          base = mix(base, uContourMajor, majorHalo * 0.04 * contourBoost);
          base = mix(base, uContourMajor, majorLine * (0.56 + uTopo * 0.16) * contourBoost);

          // Excavation pit crest rim line
          float rimLine = smoothstep(0.02, 0.09, vSockMask) * (1.0 - smoothstep(0.09, 0.22, vSockMask));
          base = mix(base, uContourMajor, rimLine * 0.34 * uContours);

          // Light veil on terrain (keeps crisp contours while staying airy)
          vec3 frostTint = mix(uPaper, vec3(0.955, 0.982, 0.992), 0.30);
          float frostMix = 0.06 + 0.04 * smoothstep(14.0, 38.0, vDistance);
          base = mix(base, frostTint, frostMix);

          // Seamless white horizon dissolve so hero headline & outer edges blend into #ffffff
          float edgeFog = smoothstep(19.0, 31.0, length(vP.xz * vec2(0.55, 0.9)));
          float distFog = smoothstep(26.0, 48.0, vDistance) * 0.7 * (1.0 - uTopDown);
          float fog = clamp(max(edgeFog, distFog), 0.0, 1.0);
          base = mix(base, uPaper, uData * 0.18);
          gl_FragColor = vec4(mix(uPaper, mix(base, uPaper, fog), uReveal), 1.0);
          #include <colorspace_fragment>
        }`,
      side: THREE.DoubleSide,
    });

    // Displaced shadow-receiver material sharing the exact same terrain/socket vertex deformation
    const shadowMat = new THREE.ShadowMaterial({
      transparent: true,
      opacity: 0.18,
      color: "#475569",
    });
    shadowMat.onBeforeCompile = (shader) => {
      shader.uniforms.uRoad = sharedTerrainUniforms.uRoad;
      shader.uniforms.uBridge = sharedTerrainUniforms.uBridge;
      shader.uniforms.uDam = sharedTerrainUniforms.uDam;
      shader.uniforms.uSocket = sharedTerrainUniforms.uSocket;
      shader.uniforms.uSocketMix = sharedTerrainUniforms.uSocketMix;
      shader.vertexShader = shader.vertexShader
        .replace(
          "#include <common>",
          `#include <common>
          attribute float aBridgeY;
          attribute float aRoadY;
          attribute float aDamY;
          uniform float uRoad;
          uniform float uBridge;
          uniform float uDam;
          uniform vec4 uSocket;
          uniform float uSocketMix;`
        )
        .replace(
          "#include <begin_vertex>",
          `#include <begin_vertex>
          float sBridge = mix(transformed.y, aBridgeY, uBridge);
          float sRoad = mix(sBridge, aRoadY, uRoad);
          transformed.y = mix(sRoad, aDamY, uDam);
          float sDist = length((transformed.xz - uSocket.xy) * vec2(1.0, 0.84));
          float sMask = (1.0 - smoothstep(uSocket.z * 0.58, uSocket.z, sDist)) * uSocketMix;
          transformed.y = mix(transformed.y, min(transformed.y, uSocket.w), sMask) + 0.008;`
        );
    };

    // Luminous Architectural Ice-Teal Water Shader (bathymetry depth bands, flow streamlines & crisp CAD shoreline)
    const waterMat = new THREE.ShaderMaterial({
      uniforms: {
        uTime: { value: 0 },
        uDeep: { value: new THREE.Color(SCENE.waterDeep) },
        uShallow: { value: new THREE.Color(SCENE.waterShallow) },
        uEdge: { value: new THREE.Color(SCENE.waterEdge) },
        uFog: { value: new THREE.Color(SCENE.paper) },
        uOpacity: { value: 0.94 },
      },
      vertexShader: `
        varying vec3 vP;
        varying vec2 vUv;
        void main() {
          vP = (modelMatrix * vec4(position, 1.0)).xyz;
          vUv = uv;
          gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
        }`,
      fragmentShader: `
        varying vec3 vP;
        varying vec2 vUv;
        uniform float uTime;
        uniform vec3 uDeep;
        uniform vec3 uShallow;
        uniform vec3 uEdge;
        uniform vec3 uFog;
        uniform float uOpacity;

        void main() {
          float bankDist = abs(vUv.y - 0.5) * 2.0;
          vec3 col = mix(uDeep, uShallow, smoothstep(0.12, 0.95, bankDist));

          // Crisp architectural bathymetry depth rings & gentle animated current streamlines
          float bathy = abs(fract(bankDist * 4.5 - uTime * 0.045) - 0.5);
          float bathyLine = (1.0 - smoothstep(0.0, 0.055, bathy)) * smoothstep(0.32, 0.96, bankDist);
          col = mix(col, uEdge, bathyLine * 0.28);

          // Subtle longitudinal hydraulic flow dashes along river centerline
          float centerBand = 1.0 - smoothstep(0.05, 0.42, bankDist);
          float flowWave = sin(vUv.x * 78.0 - uTime * 0.85) * 0.5 + 0.5;
          float streamLine = (1.0 - smoothstep(0.0, 0.04, abs(fract(vUv.y * 6.0) - 0.5))) * smoothstep(0.55, 0.92, flowWave);
          col = mix(col, vec3(1.0), streamLine * centerBand * 0.32);

          // Razor-sharp CAD shoreline bank edge
          float bankLine = smoothstep(0.92, 0.992, bankDist);
          col = mix(col, uEdge, bankLine * 0.68);

          float edgeFog = smoothstep(15.5, 23.0, length(vP.xz * vec2(0.72, 0.92)));
          col = mix(col, uFog, edgeFog);
          gl_FragColor = vec4(col, uOpacity * (1.0 - edgeFog * 0.88));
          #include <colorspace_fragment>
        }`,
      transparent: true,
      side: THREE.DoubleSide,
    });
    const reservoirMat = waterMat.clone();
    reservoirMat.depthWrite = false;

    return {
      geo,
      river,
      line,
      alt,
      edge,
      reservoir,
      waterBoundary,
      mat,
      shadowMat,
      waterMat,
      reservoirMat,
    };
  }, []);

  useEffect(() => {
    settleUntil.current = performance.now() + 4200;
    invalidate();
  }, [requestedState, invalidate]);

  useEffect(
    () => () => {
      Object.values(resources).forEach((item) => {
        if (Array.isArray(item)) item.forEach((g) => g.dispose());
        else item.dispose();
      });
    },
    [resources]
  );

  useFrame(({ camera, clock }, delta) => {
    const frameDelta = Math.min(delta, 0.1);
    const initialFrame = previousSystem.current === null;
    const currentSystem = previousSystem.current ?? requestedState.system;
    const changingSystem = requestedState.system !== currentSystem;
    const needsFade = requestedState.stage === 5 && !requestedState.reduced && changingSystem;
    const fade = requestedState.reduced ? 1 : needsFade
      ? Math.max(0, switchFade.current - frameDelta / 0.29)
      : Math.min(1, switchFade.current + frameDelta / 0.41);
    switchFade.current = fade;
    const modelOpacity = smooth01(fade);

    // Fade just the structure and its shadows before changing the viewing angle.
    const state = needsFade && fade > 0 ? { ...requestedState, system: currentSystem } : requestedState;
    const fadedSwitch = needsFade && fade === 0;
    if (introStart.current === null) introStart.current = clock.elapsedTime;
    const elapsed = clock.elapsedTime - introStart.current;
    const intro = state.stage === 5 || state.reduced ? 1 : smooth01(Math.min(1, elapsed / 2));
    if (!state.reduced && !state.paused) ambientTime.current += frameDelta;
    const s = state.stage;

    const aspect = size.height > 0 ? size.width / size.height : 1.6;
    const isNarrowStage = size.width > 0 && size.width <= 960;

    // Exact right-hand stage framing helper: places focal point F cleanly on the open right-hand 3D canvas
    // (x_ndc = +rightNdc on desktop, 0 on stacked mobile) regardless of camera azimuth (+Z or -Z).
    const frameRightStage = (
      focus: [number, number, number],
      viewOffset: [number, number, number],
      fovDeg: number,
      rightNdc = 0.28,
      upNdc = 0.02
    ): { pos: [number, number, number, number]; look: [number, number, number] } => {
      const [fx, fy, fz] = focus;
      const [dx, dy, dz] = viewOffset;
      const dist = Math.hypot(dx, dy, dz) || 1;
      const fwdX = -dx / dist;
      const fwdY = -dy / dist;
      const fwdZ = -dz / dist;

      // right = normalize(fwd x worldUp(0,1,0)) = normalize(-fwdZ, 0, fwdX)
      const rLen = Math.hypot(-fwdZ, fwdX) || 1;
      const rx = -fwdZ / rLen;
      const rz = fwdX / rLen;

      // camUp = right x fwd
      const ux = -rz * fwdY;
      const uy = rz * fwdX - rx * fwdZ;
      const uz = rx * fwdY;

      const tanHalf = Math.tan(THREE.MathUtils.degToRad(fovDeg * 0.5));
      const effRight = isNarrowStage ? 0 : rightNdc;
      const shiftX = effRight * dist * tanHalf * aspect;
      const shiftY = upNdc * dist * tanHalf;

      return {
        pos: [fx + dx, fy + dy, fz + dz, fovDeg],
        look: [fx - rx * shiftX - ux * shiftY, fy - uy * shiftY, fz - rz * shiftX - uz * shiftY],
      };
    };

    const poses: Record<number, number[]> = {
      0: [-14.2, 9.1, 18.9, 37],
      1: [0, 70, 0.1, 27],
      2: [-12, 30, 22, 34],
      3: [-9, 16, 17, 40],
      4: [-8, 8.5, 18, 38],
      5: [-14.2, 9.1, 18.9, 37],
      6: [1, 14, 28, 44],
      7: [17, 19, 24, 43],
      12: [16, 15, 24, 47],
    };

    // Iconic 3/4 diagonal architectural hero cameras for all 5 BIM assets:
    // Every pose frames the full height (crest datum below sticky navbar down to excavated 6-pile pit)
    // cleanly on the center-right while keeping the upper-left hero typography unobstructed!
    const inspectionPoses: Record<number, [number, number, number]> = {
      0: [-11.8, 7.8, 22.6],   // Road: Twin-rib parabolic arch viaduct, 5-layer pavement X-Ray & 6-pile abutment pit
      1: [-14.2, 9.1, 18.9],   // Bridge: Full twin A/H pylons + EL +142.5m + box-girder cutaway + excavated 6-pile cap
      2: [-12.8, 7.9, 16.9],   // Pipeline: Full suspension portal towers + EL +126.8m + DN-1800 cutaway + 6-pile pit
      3: [14.6, 8.6, -16.6],   // Dam: Downstream 3/4 arch-gravity dam, Tainter gates, penstock X-Ray & grout curtain pit
      4: [-7.9, 8.8, 17.8],    // Building: Full 6-story shear-core frame + EL +156.0m + terraced podium & caisson pit
    };
    const inspectionTargets: Record<number, [number, number, number]> = {
      0: [-3.9, 1.45, 5.8],
      1: [-5.0, 2.55, -0.15],
      2: [-4.8, 1.65, -0.15],
      3: [2.45, 1.35, 1.1],
      4: [0.25, 2.85, 1.1],
    };

    // Site-datum elevations anchor the layer and platform views to the model.
    const rMidX = Math.sin(roadZ(0) * 0.24) * 1.5;
    const rFx = rMidX - 4.78;
    const rFz = roadZ(rFx);
    const rFy = height(rFx, rFz) + 0.08;
    const rCutX = rMidX - 2.8;

    const bNearZ = route(-4.2);
    const bNearY = height(-4.2, bNearZ) - 0.14;

    const pNearZ = route(-3.9);
    const pNearTerrain = height(-3.9, pNearZ);
    const pCutZ = route(-5.65);
    const pCutY = height(-5.65, pCutZ) + 0.46;

    const bldgBaseY = height(3.8, 1.2) + 0.15;

    const tierTargets: Record<number, Record<number, [number, number, number]>> = {
      0: {
        0: [rFx, rFy - 0.36, rFz + 0.12], // Excavated 6-pile arch thrust pit + MSE walls
        1: [rMidX - 0.2, roadGrade(rMidX) - 0.45, roadZ(rMidX)], // Twin parabolic arch ribs, spandrels & bearings
        2: [rCutX, roadGrade(rCutX) - 0.28, roadZ(rCutX) + 0.24], // X-Ray arch rib/spandrel rebar & PT deck ducts
        3: [rMidX - 1.0, roadGrade(rMidX - 1.0), roadZ(rMidX - 1.0)], // Precast I-girders, deck slab, sub-base & asphalt
        4: [rMidX + 0.2, roadGrade(rMidX) + 0.35, roadZ(rMidX)], // Guardrails, sign truss gantry & corridor lighting
      },
      1: {
        0: [-4.2, bNearY - 0.35, bNearZ + 0.16], // Excavated 6-pile cofferdam, walers, dowels & spirals
        1: [0.1, deck(0.1) + 1.05, 0.0], // Twin A/H pylons, pot bearings, inspection traveler & hammerhead piers
        2: [-5.45, deck(-5.45) - 0.22, route(-5.45) + 0.22], // Hollow twin-cell diaphragms, 6 PT ducts & rebar cage
        3: [-3.2, deck(-3.2), route(-3.2)], // Box-girder deck, median barrier, joints & asphalt
        4: [-1.6, deck(-1.6) + 1.45, route(-1.6)], // 64 stay cables, damper sleeves, saddles & luminaires
      },
      2: {
        0: [-3.9, pNearTerrain - 0.38, pNearZ + 0.14], // Excavated 6-pile portal pit, thrust block & footings
        1: [-0.8, pNearTerrain + 1.15, 0.02], // Twin A-frame suspension portals & saddle piers
        2: [-5.55, pCutY - 0.08, pCutZ + 0.18], // DN-1800 X-Ray casing, ring stiffeners & PT anchors
        3: [-1.8, pNearTerrain + 0.52, 0.02], // Twin DN-1800 mains, flanges & catwalk grating deck
        4: [-2.6, pNearTerrain + 1.25, 0.05], // 3D Warren truss, catenary cables & valve manifold
      },
      3: {
        0: [-2.35, -0.25, -0.95], // Baffled stilling basin, 6-pile pit & grout curtain
        1: [-1.1, 1.45, 0.15], // Double-curvature arch monoliths, intake tower & spillway piers
        2: [-3.65, 1.15, 0.12], // Upper/lower galleries, penstock rings & rock anchors
        3: [0.0, 1.72, -0.15], // Ogee spillway chute, training walls & crest deck
        4: [-0.95, 1.68, -0.55], // Radial Tainter gates, hoist crane gantry & powerhouse
      },
      4: {
        0: [2.55, bldgBaseY - 0.55, 2.25], // Excavated 6-caisson pit & terraced hillside podium
        1: [3.8, bldgBaseY + 1.85, 1.2], // Central RC shear core, 6F columns & moment girders
        2: [2.75, bldgBaseY + 1.35, 1.95], // Coupled shear-core seismic rebar & PT slab tendons
        3: [3.8, bldgBaseY + 1.85, 1.2], // 6 PT floor slabs & column drop-panel capitals
        4: [3.95, bldgBaseY + 2.05, 1.2], // Curtain wall, sunshade louvers & rooftop solar canopy
      },
    };

    const workspaceFocusSpecs: Record<number, { focus: [number, number, number]; offset: [number, number, number] }> = {
      0: { focus: [rMidX - 0.8, roadGrade(rMidX) + 0.55, roadZ(rMidX)], offset: [-7.8, 5.2, 12.6] },
      1: { focus: [-1.8, deck(-1.8) + 0.95, 0.0], offset: [-9.8, 5.4, 15.6] },
      2: { focus: [-1.8, pNearTerrain + 1.35, 0.0], offset: [-8.6, 5.4, 13.2] },
      3: { focus: [-0.5, 1.85, 0.0], offset: [9.4, 5.8, -11.4] },
      4: { focus: [3.6, bldgBaseY + 2.35, 1.25], offset: [-7.4, 4.8, 11.6] },
    };

    const spread = state.layerSpread ?? 0;
    const selectedTier = state.activeTier ?? null;
    const [lx, ly, lz] = inspectionTargets[state.system] ?? inspectionTargets[1];
    const baseExplorerPose = state.structuralView ? (inspectionPoses[state.system] ?? inspectionPoses[1]) : [-8, 13, 22];
    const [baseX, baseY, baseZ] = baseExplorerPose;
    const explorerFov = THREE.MathUtils.clamp(42 + (1 - aspect) * 36, 42, 64);
    const tierTarget = selectedTier !== null && spread > 0.08 ? tierTargets[state.system]?.[selectedTier] : undefined;
    const workspaceSpec = !tierTarget && state.workspaceOverview
      ? workspaceFocusSpecs[state.system] ?? workspaceFocusSpecs[1]
      : null;
    const workspacePreset = workspaceSpec
      ? frameRightStage(workspaceSpec.focus, workspaceSpec.offset, explorerFov, 0.26, 0.02)
      : null;
    const explorerPose = [baseX, baseY, baseZ, explorerFov];
    const current = state.topDown ? [0, 32, 2.5, 42] : s === 5 ? explorerPose : (poses[s] ?? poses[7]);
    const previous = state.storytelling ? (poses[Math.max(0, s - 1)] ?? current) : current;
    const transition = state.storytelling ? smooth01(state.progress / 0.42) : 1;
    const [x, y, z, fov] = current.map((v, i) => THREE.MathUtils.lerp(previous[i], v, transition));
    const driftScale = s === 5 ? 0 : 1;
    const drift = state.reduced || state.paused ? 0 : Math.sin(ambientTime.current * 0.12) * 0.14 * driftScale;
    const camSign = z < 0 ? -1 : 1;

    targetCamera.set(
      x + (state.reduced ? 0 : pointer.current.x * 0.42 * driftScale * camSign) + drift,
      y + (state.reduced ? 0 : -pointer.current.y * 0.22 * driftScale),
      z + (state.reduced ? 0 : pointer.current.y * 0.24 * driftScale)
    );

    if (state.topDown) {
      targetLook.set(-1.5, 0.5, 0);
    } else if (s === 5) {
      targetLook.set(lx, ly, lz);
      const framingDistance = targetCamera.distanceTo(targetLook);
      if (tierTarget) {
        targetLook.set(
          THREE.MathUtils.lerp(lx, tierTarget[0], 0.18),
          THREE.MathUtils.lerp(ly, tierTarget[1], 0.18),
          THREE.MathUtils.lerp(lz, tierTarget[2], 0.18)
        );
      } else if (workspacePreset) {
        const orbitBlend = 0.3;
        targetLook.set(
          THREE.MathUtils.lerp(lx, workspacePreset.look[0], orbitBlend),
          THREE.MathUtils.lerp(ly, workspacePreset.look[1], orbitBlend),
          THREE.MathUtils.lerp(lz, workspacePreset.look[2], orbitBlend)
        );
        targetCamera.set(
          THREE.MathUtils.lerp(baseX, workspacePreset.pos[0], orbitBlend),
          THREE.MathUtils.lerp(baseY, workspacePreset.pos[1], orbitBlend),
          THREE.MathUtils.lerp(baseZ, workspacePreset.pos[2], orbitBlend)
        );
      }
      targetCamera.sub(targetLook).setLength(framingDistance).add(targetLook);
    } else {
      targetLook.set(s === 7 ? -1 : s === 0 || s === 12 ? -3 : -2.5, 1.8, 0);
    }
    // Opposite-bank views need a cut; interpolating across the river takes the camera through the model.
    const oppositeBankSwitch = s === 5 && state.system !== currentSystem &&
      camera.position.z * targetCamera.z < 0;
    previousSystem.current = state.system;
    const cut = initialFrame || fadedSwitch || oppositeBankSwitch;
    const ease = state.reduced || cut ? 1 : 1 - Math.exp(-frameDelta * 3.2);
    const terrainEase = s === 5 && !state.reduced && !initialFrame ? 1 - Math.exp(-frameDelta * 3.4) : ease;
    camera.position.lerp(targetCamera, ease);
    lookAt.current.lerp(targetLook, ease);
    camera.lookAt(lookAt.current);
    const perspective = camera as THREE.PerspectiveCamera;
    perspective.fov = THREE.MathUtils.lerp(perspective.fov, fov, ease);
    perspective.updateProjectionMatrix();

    if (riverMesh.current) {
      const wMat = riverMesh.current.material as THREE.ShaderMaterial;
      wMat.uniforms.uTime.value = ambientTime.current;
    }

    if (ground.current) {
      const material = ground.current.material as THREE.ShaderMaterial;
      material.uniforms.uTopo.value = THREE.MathUtils.lerp(
        material.uniforms.uTopo.value,
        s === 1 ? 0.2 : s === 2 ? transition : 0.68,
        ease
      );
      material.uniforms.uContours.value = THREE.MathUtils.lerp(
        material.uniforms.uContours.value,
        s === 5 && state.contours === false ? 0 : 1,
        ease
      );
      material.uniforms.uTopDown.value = THREE.MathUtils.lerp(material.uniforms.uTopDown.value, state.topDown ? 1 : 0, ease);
      material.uniforms.uData.value = THREE.MathUtils.lerp(material.uniforms.uData.value, s === 6 ? 1 : 0, ease);
      // Start reshaping as the old model fades and continue through the camera handoff.
      material.uniforms.uRoad.value = THREE.MathUtils.lerp(material.uniforms.uRoad.value, s === 5 && requestedState.system === 0 ? 1 : 0, terrainEase);
      material.uniforms.uBridge.value = THREE.MathUtils.lerp(
        material.uniforms.uBridge.value,
        (s >= 4 && s !== 5) || (s === 5 && requestedState.system === 1) ? 1 : 0,
        terrainEase
      );
      material.uniforms.uDam.value = THREE.MathUtils.lerp(material.uniforms.uDam.value, s === 5 && requestedState.system === 3 ? 1 : 0, terrainEase);
      const rMidX = Math.sin(roadZ(0) * 0.24) * 1.5;
      const rFx = rMidX - 4.78;
      const rFz = roadZ(rFx);
      const activeSys = s === 5 ? state.system : 1;
      const socketMap: Record<number, [number, number, number, number]> = {
        0: [rFx - 0.18, rFz + 0.28, 2.45, height(rFx, rFz) - 1.58],
        1: [-4.32, route(-4.2) + 0.28, 2.85, height(-4.2, route(-4.2)) - 1.56],
        2: [-4.05, route(-3.9) + 0.24, 2.48, height(-3.9, route(-3.9)) - 1.52],
        3: [-3.95, 0.22 - 0.85, 2.55, -1.48],
        4: [2.45, 2.35, 2.48, height(3.8, 1.2) - 1.52],
      };
      const [sx, sz, sr, sf] = socketMap[activeSys] ?? socketMap[1];
      (material.uniforms.uSocket.value as THREE.Vector4).set(sx, sz, sr, sf);
      const socketEnabled = state.structure && !state.topDown && (s >= 4 || s === 0);
      material.uniforms.uSocketMix.value = s === 5
        ? (socketEnabled ? modelOpacity : 0)
        : THREE.MathUtils.lerp(material.uniforms.uSocketMix.value, socketEnabled ? 1 : 0, ease);
      material.uniforms.uReveal.value = intro;
      ground.current.visible = state.terrain;
      const relief = s === 1 ? THREE.MathUtils.lerp(1, 0.14, transition) : s === 2 ? THREE.MathUtils.lerp(0.14, 1, transition) : 1;
      ground.current.scale.y = THREE.MathUtils.lerp(ground.current.scale.y, relief, ease);
      if (groundShadow.current) {
        groundShadow.current.visible = state.terrain;
        groundShadow.current.scale.y = ground.current.scale.y;
        const shadowMaterial = groundShadow.current.material;
        if (shadowMaterial && !Array.isArray(shadowMaterial) && "opacity" in shadowMaterial) {
          shadowMaterial.opacity = 0.18 * modelOpacity;
        }
      }
    }

    const assemblyTarget = s === 0 ? 1 : s < 4 ? 0 : s === 4 ? state.progress : 1;
    assemblyProgress.current = state.reduced ? assemblyTarget : THREE.MathUtils.lerp(assemblyProgress.current, assemblyTarget, ease);
    const assembled = assemblyProgress.current;
    const type = s === 5 ? state.system : 1;

    [road, bridge, pipe, dam, building].forEach((ref, i) => {
      if (!ref.current) return;
      const target = (s === 5 || s >= 4 || s === 0) && state.structure && i === type ? assembled : 0;
      const rawReveal = THREE.MathUtils.lerp(
        ref.current.userData.reveal ?? (i === type ? 1 : 0),
        target > 0 ? 1 : 0,
        state.reduced || cut ? 1 : 1 - Math.exp(-frameDelta * 5.6)
      );
      ref.current.userData.reveal = target === 0 && rawReveal < 0.03 ? 0 : rawReveal;
      const reveal = ref.current.userData.reveal * modelOpacity;
      ref.current.scale.y = 1;
      ref.current.visible = reveal > 0.008;

      if (!ref.current.userData.layerCache) {
        const tierBuckets: Array<{ group: THREE.Object3D; tier: number; materials: THREE.Material[] }> = [];
        const tieredMaterials = new Set<THREE.Material>();
        const allMaterials = new Set<THREE.Material>();

        ref.current.traverse((child) => {
          if (typeof child.userData?.bimTier === "number") {
            const mats = new Set<THREE.Material>();
            child.traverse((sub) => {
              if (
                (sub instanceof THREE.Mesh || sub instanceof THREE.LineSegments || sub instanceof THREE.Sprite) &&
                !(sub.material instanceof THREE.ShaderMaterial)
              ) {
                (Array.isArray(sub.material) ? sub.material : [sub.material]).forEach((m) => {
                  mats.add(m);
                  tieredMaterials.add(m);
                });
              }
            });
            tierBuckets.push({ group: child, tier: child.userData.bimTier as number, materials: Array.from(mats) });
          }
          if (
            (child instanceof THREE.Mesh || child instanceof THREE.LineSegments || child instanceof THREE.Sprite) &&
            !(child.material instanceof THREE.ShaderMaterial)
          ) {
            (Array.isArray(child.material) ? child.material : [child.material]).forEach((m) => allMaterials.add(m));
          }
        });

        const rootMaterials = Array.from(allMaterials).filter((m) => !tieredMaterials.has(m));
        ref.current.userData.layerCache = { tierBuckets, rootMaterials };
      }

      const { tierBuckets, rootMaterials } = ref.current.userData.layerCache as {
        tierBuckets: Array<{ group: THREE.Object3D; tier: number; materials: THREE.Material[] }>;
        rootMaterials: THREE.Material[];
      };

      const tierEase = state.reduced ? 1 : 1 - Math.exp(-frameDelta * 6.8);
      const explodeSteps = [0, 0.52, 1.08, 1.64, 2.22];

      tierBuckets.forEach(({ group, tier, materials }) => {
        const isIsolated = selectedTier !== null && spread > 0.08;
        const targetOffsetY = isIsolated
          ? tier === selectedTier
            ? 0
            : (tier - selectedTier) * 0.46 * spread
          : (explodeSteps[tier] ?? 0) * spread;
        const included = state.assembledTiers?.includes(tier) ?? true;
        const targetAlpha = isIsolated && tier !== selectedTier ? 0.1 : 1;

        group.position.y = THREE.MathUtils.lerp(group.position.y, targetOffsetY, tierEase);
        // Fade new layers in, but remove future layers before rendering the current step.
        const curAlpha = included
          ? THREE.MathUtils.lerp(group.userData.curAlpha ?? 1, targetAlpha, tierEase)
          : 0;
        group.userData.curAlpha = curAlpha;
        group.visible = curAlpha > 0.01;

        materials.forEach((material) => {
          material.userData.baseOpacity ??= material.opacity;
          material.userData.baseDepthWrite ??= material.depthWrite;
          material.transparent = true;
          material.opacity = material.userData.baseOpacity * reveal * curAlpha;
          material.depthWrite = Boolean(material.userData.baseDepthWrite) && reveal > 0.5 && curAlpha > 0.55;
        });
      });

      const rootAlpha = selectedTier !== null && spread > 0.08 ? 0.24 : 1;
      rootMaterials.forEach((material) => {
        material.userData.baseOpacity ??= material.opacity;
        material.userData.baseDepthWrite ??= material.depthWrite;
        material.transparent = true;
        material.opacity = material.userData.baseOpacity * reveal * rootAlpha;
        material.depthWrite = Boolean(material.userData.baseDepthWrite) && reveal > 0.5 && rootAlpha > 0.55;
      });
    });

    if (s === 12 && finalStart.current === null) finalStart.current = clock.elapsedTime;
    if (s !== 12) finalStart.current = null;
    const finalElapsed = finalStart.current === null ? 0 : clock.elapsedTime - finalStart.current;
    const overlays = sceneOverlayVisibility(state, elapsed, finalElapsed);
    if (alignment.current) {
      const material = alignment.current.material as THREE.MeshBasicMaterial;
      material.opacity = THREE.MathUtils.lerp(
        material.opacity,
        s === 0 ? 0.3 : s === 3 ? smooth01((state.progress - 0.3) / 0.4) : s >= 4 ? 0.65 : 0,
        ease
      );
      const draw =
        s === 3
          ? smooth01((state.progress - 0.3) / 0.55)
          : s === 12 && !state.reduced
          ? Math.min(1, finalElapsed / 2)
          : s === 0 && !state.reduced
          ? Math.min(1, Math.max(0, (elapsed - 1) / 2))
          : 1;
      alignment.current.geometry.setDrawRange(0, Math.floor(draw * 179) * 6);
      alignment.current.visible = overlays.alignment;
    }
    if (alternatives.current) {
      alternatives.current.visible = overlays.alternatives;
      alternatives.current.children.forEach((child, i) => {
        const mesh = child as THREE.Mesh;
        const material = mesh.material as THREE.MeshBasicMaterial;
        material.opacity = 0.55 * (1 - smooth01((state.progress - 0.4 - i * 0.1) / 0.4));
      });
    }
    if (boundary.current) {
      boundary.current.visible = overlays.boundary;
      boundary.current.scale.y = ground.current?.scale.y ?? 1;
      const edgeMesh = boundary.current.children[0] as THREE.Mesh;
      edgeMesh.geometry.setDrawRange(0, Math.floor((s === 1 ? smooth01((state.progress - 0.1) / 0.6) : 1) * 160) * 6);
    }
    if (nodes.current) {
      nodes.current.visible = state.terrain;
      nodes.current.scale.y = ground.current?.scale.y ?? 1;
    }
    if (riverMesh.current) riverMesh.current.visible = state.hydrology;
    if (riverShadow.current) {
      riverShadow.current.visible = state.hydrology;
      (riverShadow.current.material as THREE.ShadowMaterial).opacity = 0.24 * modelOpacity;
    }
    if (reservoir.current) {
      const damGrade = resources.mat.uniforms.uDam.value;
      reservoir.current.visible = state.hydrology && damGrade > 0.002;
      const surfaceMesh = reservoir.current.children[0] as THREE.Mesh | undefined;
      const surfaceMat = surfaceMesh?.material as THREE.ShaderMaterial | undefined;
      if (surfaceMat?.uniforms) {
        surfaceMat.uniforms.uTime.value = ambientTime.current;
        surfaceMat.uniforms.uOpacity.value = 0.94 * damGrade;
      }
      for (const shoreline of reservoir.current.children.slice(1) as THREE.Mesh[]) {
        (shoreline.material as THREE.MeshBasicMaterial).opacity = 0.65 * damGrade;
      }
    }
    if (fade < 1 || (!state.paused && !state.reduced) || (!state.reduced && elapsed < 5) || performance.now() < settleUntil.current) invalidate();
  });

  return (
    <>
      <ambientLight intensity={0.62} color="#f6f9fb" />
      <hemisphereLight args={["#ffffff", "#b8c7d4", 0.62]} />
      <directionalLight
        position={[-11, 14.5, 10.5]}
        intensity={2.15}
        color="#fffdf8"
        castShadow
        shadow-mapSize={[2048, 2048]}
        shadow-bias={-0.0003}
        shadow-camera-left={-18}
        shadow-camera-right={18}
        shadow-camera-top={18}
        shadow-camera-bottom={-18}
        shadow-camera-near={1}
        shadow-camera-far={56}
      />
      <directionalLight position={[12, 8.5, -10.5]} intensity={0.55} color="#d6e4ee" />

      {/* Architectural White Contoured + TIN Wireframe Terrain + Synced Displaced Shadow Receiver */}
      <mesh ref={ground} geometry={resources.geo} material={resources.mat} />
      <mesh ref={groundShadow} geometry={resources.geo} material={resources.shadowMat} receiveShadow visible={requestedState.terrain} />

      {/* River Channel + Projected Structural Cast Shadow across the Water (just like reference image!) */}
      <mesh ref={riverMesh} geometry={resources.river} material={resources.waterMat} />
      <mesh ref={riverShadow} geometry={resources.river} position={[0, 0.006, 0]} receiveShadow>
        <shadowMaterial transparent opacity={0.24} color="#476678" />
      </mesh>

      <group ref={boundary}>
        <mesh geometry={resources.edge}>
          <meshBasicMaterial color={SCENE.tealBright} transparent opacity={0.65} side={THREE.DoubleSide} />
        </mesh>
      </group>
      <group ref={alternatives}>
        {resources.alt.map((g, i) => (
          <mesh geometry={g} key={i}>
            <meshBasicMaterial color={SCENE.contour} transparent opacity={0.35} side={THREE.DoubleSide} />
          </mesh>
        ))}
      </group>

      {/* All 5 BIM Cutaway Infrastructure Assets */}
      <group ref={road}>
        <RoadStructure />
      </group>

      <group ref={bridge}>
        <BridgeStructure />
      </group>

      <group ref={pipe}>
        <PipelineStructure />
      </group>

      <group ref={dam}>
        <DamStructure />
      </group>

      <group ref={reservoir} visible={false}>
        <mesh geometry={resources.reservoir} material={resources.reservoirMat} />
        {resources.waterBoundary.map((g, i) => (
          <mesh key={i} geometry={g}>
            <meshBasicMaterial color={SCENE.waterEdge} transparent depthWrite={false} opacity={0.65} side={THREE.DoubleSide} />
          </mesh>
        ))}
      </group>

      <group ref={building}>
        <BuildingStructure />
      </group>

      <mesh ref={alignment} geometry={resources.line} position={[0, 0.05, 0]}>
        <meshBasicMaterial color={SCENE.teal} transparent opacity={0} side={THREE.DoubleSide} />
      </mesh>

      {/* Orange Survey Control Pins & Dashed Traverse Polylines on Real Terrain */}
      <group ref={nodes}>
        <SurveyControlPins stations={SURVEY_TRAVERSE_A} heightFn={fullTerrainHeight} />
        <SurveyControlPins stations={SURVEY_TRAVERSE_B} heightFn={fullTerrainHeight} />
      </group>
    </>
  );
}

function ContextObserver({ onLost }: { onLost: () => void }) {
  const { gl } = useThree();
  useEffect(() => observeSceneContext(gl.domElement, onLost, () => gl.getContext().isContextLost()), [gl, onLost]);
  return null;
}

class SceneBoundary extends Component<{ children: ReactNode; fallback: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  render() {
    return this.state.failed ? this.props.fallback : this.props.children;
  }
}

export default function EngineeringTerrain({
  state,
  pointer,
}: {
  state: TerrainState;
  pointer: React.RefObject<{ x: number; y: number }>;
}) {
  const [contextLost, setContextLost] = useState(false);
  const handleContextLoss = useCallback(() => setContextLost(true), []);
  const fallback = (
    <div className="geo-scene-fallback">
      <svg viewBox="0 0 1400 800" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
        {Array.from({ length: 35 }, (_, i) => (
          <path
            key={i}
            d={`M0 ${350 + i * 14} Q250 ${60 + i * 20} 490 ${300 + i * 12} T900 ${200 + i * 18} T1500 ${100 + i * 20}`}
            fill="none"
            stroke={SCENE.contour}
            strokeOpacity=".4"
          />
        ))}
        <path d="M0 700 Q450 600 780 470 T1400 500" fill="none" stroke={SCENE.teal} strokeWidth="2" />
      </svg>
      <span>Illustrative terrain · 3D view unavailable</span>
    </div>
  );
  if (contextLost) return fallback;
  return (
    <SceneBoundary fallback={fallback}>
      <Canvas
        shadows="soft"
        frameloop="demand"
        dpr={[1, 2]}
        camera={{ position: [-14.2, 9.1, 18.9], fov: 42, near: 0.1, far: 120 }}
        gl={{
          antialias: true,
          alpha: true,
          powerPreference: "high-performance",
          toneMapping: THREE.ACESFilmicToneMapping,
          toneMappingExposure: 1.04,
        }}
        fallback={fallback}
      >
        <ContextObserver onLost={handleContextLoss} />
        <StudioEnvironment />
        <Landscape state={state} pointer={pointer} />
      </Canvas>
    </SceneBoundary>
  );
}
