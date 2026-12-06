"use client";

import { BridgeStructure, RoadStructure, PipelineStructure, DamStructure, damCurveZ } from "./StructuralDetails";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { Component, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { observeSceneContext } from "./sceneContext";
import { sceneOverlayVisibility } from "./sceneVisibility";
import * as THREE from "three";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import { SCENE, type TerrainPalette, type StructureFinish } from "./scene-theme";
import { getMaterialTextures } from "./scene-textures";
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
  palette?: TerrainPalette;
  finish?: StructureFinish;
};

function ridgedElevation(x: number, z: number) {
  // Deterministic multi-angle ridged multifractal + erosion channels for carved mountain geology
  const r1 = 1 - Math.abs(Math.sin(x * 0.68 + z * 0.41) * Math.cos(z * 0.53 - x * 0.27));
  const r2 = 1 - Math.abs(Math.sin(x * 1.45 - z * 1.12));
  const gully = Math.abs(Math.sin(x * 0.92 + Math.cos(z * 0.75) * 1.3));
  return (r1 * 0.24 + r2 * 0.09) * (0.65 + 0.35 * gully);
}

function BridgeDetails() {
  const concreteTex = useMemo(() => getMaterialTextures("concrete"), []);
  const details = useMemo(
    () =>
      [-8, -6, -4, -2, 0, 2, 4, 6, 8].map((x) => (
        <group key={x} position={[x, deck(x), route(x)]} rotation={[0, -Math.atan(0.005 * x), Math.atan(0.02)]}>
          <mesh position={[0, -0.105, 0]} castShadow receiveShadow>
            <boxGeometry args={[3.9, 0.08, 0.72]} />
            <meshStandardMaterial
              color={SCENE.concrete}
              metalness={0.04}
              roughness={0.86}
              map={concreteTex?.map ?? null}
              normalMap={concreteTex?.normalMap ?? null}
              normalScale={new THREE.Vector2(1.15, 1.15)}
              roughnessMap={concreteTex?.roughnessMap ?? null}
            />
          </mesh>
        </group>
      )),
    [concreteTex]
  );
  return <>{details}</>;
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

/** Curved arch-gravity concrete dam body geometry. */
function buildCurvedDamGeometry() {
  const segsX = 40;
  const profile: [number, number][] = [
    [-0.22, 0],
    [-0.22, 2.4],
    [0.24, 2.4],
    [0.52, 1.55],
    [1.1, 0.65],
    [1.72, 0],
    [-0.22, 0],
  ];
  const positions: number[] = [];
  const uvs: number[] = [];
  const indices: number[] = [];

  for (let i = 0; i <= segsX; i++) {
    const u = i / segsX;
    const x = -8 + u * 16;
    const curveZ = damCurveZ(x);
    for (let j = 0; j < profile.length; j++) {
      const [pzOffset, py] = profile[j];
      const z = curveZ - pzOffset;
      positions.push(x, py, z);
      uvs.push(u * 4, j / (profile.length - 1));
    }
  }

  const stride = profile.length;
  for (let i = 0; i < segsX; i++) {
    for (let j = 0; j < stride - 1; j++) {
      const a = i * stride + j;
      const b = (i + 1) * stride + j;
      const c = (i + 1) * stride + (j + 1);
      const d = i * stride + (j + 1);
      indices.push(a, b, d, b, c, d);
    }
  }

  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  geometry.setAttribute("uv", new THREE.Float32BufferAttribute(uvs, 2));
  geometry.setIndex(indices);
  geometry.computeVertexNormals();
  return geometry;
}

/** Procedural studio/sky PMREM environment for realistic metallic & water specular reflections. */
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

function Landscape({ state, pointer }: { state: TerrainState; pointer: React.RefObject<{ x: number; y: number }> }) {
  const { invalidate } = useThree();

  const ground = useRef<THREE.Mesh>(null);
  const bridge = useRef<THREE.Group>(null);
  const bridgeDeck = useRef<THREE.Group>(null);
  const bridgeDetail = useRef<THREE.Group>(null);
  const riverMesh = useRef<THREE.Mesh>(null);
  const road = useRef<THREE.Group>(null);
  const pipe = useRef<THREE.Group>(null);
  const dam = useRef<THREE.Group>(null);
  const alignment = useRef<THREE.Mesh>(null);
  const alternatives = useRef<THREE.Group>(null);
  const boundary = useRef<THREE.Group>(null);
  const nodes = useRef<THREE.Group>(null);
  const settleUntil = useRef(0);
  const assemblyProgress = useRef(1);
  const ambientTime = useRef(0);
  const introStart = useRef<number | null>(null);
  const finalStart = useRef<number | null>(null);
  const lookAt = useRef(new THREE.Vector3(-2.2, 2.0, 0.2));
  const targetCamera = useMemo(() => new THREE.Vector3(), []);
  const targetLook = useMemo(() => new THREE.Vector3(), []);

  const concreteTex = useMemo(() => getMaterialTextures("concrete"), []);
  const asphaltTex = useMemo(() => getMaterialTextures("asphalt"), []);
  const steelTex = useMemo(() => getMaterialTextures("steel"), []);
  const hardwareTex = useMemo(() => getMaterialTextures("hardware"), []);

  const resources = useMemo(() => {
    // 240x240 terrain grid extending wide on X so left-side hills & approach road never cut off in mid-air
    const geo = new THREE.PlaneGeometry(64, 42, 240, 240);
    geo.rotateX(-Math.PI / 2);
    const pos = geo.attributes.position;
    const bridgeHeights = new Float32Array(pos.count);
    const roadHeights = new Float32Array(pos.count);
    for (let i = 0; i < pos.count; i++) {
      const x = pos.getX(i);
      const z = pos.getZ(i);
      const baseH = height(x, z);
      const riverDist = Math.abs(x - Math.sin(z * 0.24) * 1.5);
      const riverClear = smooth01((riverDist - 1.6) / 1.4);
      const pipeClear = smooth01((Math.abs(z - route(x)) - 1.2) / 1.2);
      const roadClear = smooth01((Math.abs(z - roadZ(x)) - 1.1) / 1.1);
      const ridgeBoost = ridgedElevation(x, z) * riverClear * pipeClear * roadClear * smooth01((baseH - 0.55) / 1.1);
      const original = baseH + ridgeBoost;

      const blend =
        Math.abs(x) > 10 && Math.abs(x) < 26.5
          ? (1 - smooth01((Math.abs(z - route(x)) - 0.56) / 1.64)) * (1 - smooth01(Math.abs(x) - 25.5))
          : 0;
      const roadDistance = Math.abs(z - roadZ(x));
      const earthworkWidth = 0.72 + Math.abs(roadGrade(x) - original) * 1.6;
      const roadRiverClear = smooth01((riverDist - 1.85) / 0.85);
      const roadBlend =
        (1 - smooth01((roadDistance - 0.64) / Math.max(0.18, earthworkWidth - 0.64))) *
        (1 - smooth01(Math.abs(x) - 25.5)) *
        roadRiverClear;
      pos.setY(i, original);
      bridgeHeights[i] = THREE.MathUtils.lerp(original, deck(x) - 0.1, blend);
      roadHeights[i] = THREE.MathUtils.lerp(original, roadGrade(x) - 0.12, roadBlend);
    }
    geo.setAttribute("aBridgeY", new THREE.BufferAttribute(bridgeHeights, 1));
    geo.setAttribute("aRoadY", new THREE.BufferAttribute(roadHeights, 1));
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
        const z = -18 + (i * 36) / 179;
        return new THREE.Vector3(Math.sin(z * 0.24) * 1.5, 0.18, z);
      }),
      1.15
    );
    const bridgeRoad = ribbon(points("bridge"), 0.94);
    const groundRoad = ribbon(
      points("road").map((p) => p.clone().add(new THREE.Vector3(0, 0.04, 0))),
      0.78
    );
    const roadShoulder = ribbon(
      points("road").map((p) => p.clone().add(new THREE.Vector3(0, 0.02, 0))),
      1.04
    );
    const roadLine = ribbon(
      points("road").map((p) => p.add(new THREE.Vector3(0, 0.05, 0))),
      0.018
    );
    const roadEdges = [-0.37, 0.37].map((z) =>
      ribbon(
        points("road").map((p) => p.add(new THREE.Vector3(0, 0.05, z))),
        0.014
      )
    );
    const bridgeEdges = [-0.41, 0.41].map((z) =>
      ribbon(
        points("bridge").map((p) => p.add(new THREE.Vector3(0, 0.012, z))),
        0.016
      )
    );
    const line = ribbon(points("bridge"), 0.012);
    const railA = ribbon(
      points("bridge").map((p) => p.clone().add(new THREE.Vector3(0, 0.16, 0.52))),
      0.026
    );
    const railB = ribbon(
      points("bridge").map((p) => p.clone().add(new THREE.Vector3(0, 0.16, -0.52))),
      0.026
    );
    const pipeGeo = new THREE.TubeGeometry(new THREE.CatmullRomCurve3(points("pipe")), 180, 0.09, 12, false);
    const alt = [ribbon(points("pipe", 2.5), 0.027), ribbon(points("pipe", -2.7), 0.027)];

    const damBody = buildCurvedDamGeometry();

    const shores = [-1, 1].map((direction) =>
      Array.from({ length: 140 }, (_, i) => {
        const z = 0.28 + (i * 16) / 139;
        let x = Math.sin(z * 0.24) * 1.5;
        for (let step = 0; step < 220 && height(x, z) < 1.95; step++) x += direction * 0.04;
        return new THREE.Vector3(x, 1.96, z);
      })
    );
    const waterVertices: number[] = [];
    const waterIndices: number[] = [];
    const waterUvs: number[] = [];
    shores[0].forEach((p, i) => {
      waterVertices.push(p.x, 1.95, p.z, shores[1][i].x, 1.95, p.z);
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
    const waterBoundary = shores.map((pts) => ribbon(pts, 0.02));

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

    const mat = new THREE.ShaderMaterial({
      uniforms: {
        uTopo: { value: 0.45 },
        uContours: { value: 1 },
        uTopDown: { value: 0 },
        uReveal: { value: 1 },
        uMap: { value: 0 },
        uRoad: { value: 0 },
        uBridge: { value: 0 },
        uData: { value: 0 },
        uPaper: { value: new THREE.Color(SCENE.paper) },
        uPebble: { value: new THREE.Color(SCENE.pebble) },
        uSoil: { value: new THREE.Color(SCENE.soil) },
        uSlope: { value: new THREE.Color(SCENE.slope) },
        uRock: { value: new THREE.Color(SCENE.rock) },
        uChalk: { value: new THREE.Color(SCENE.chalk) },
        uContour: { value: new THREE.Color(SCENE.contour) },
      },
      vertexShader: `
        attribute float aBridgeY;
        attribute float aRoadY;
        uniform float uRoad;
        uniform float uBridge;
        varying vec3 vP;
        varying vec3 vN;
        varying float vDistance;
        void main() {
          vP = position;
          vP.y = mix(position.y, aBridgeY, uBridge);
          vP.y = mix(vP.y, aRoadY, uRoad);
          vN = normal;
          vec4 eye = modelViewMatrix * vec4(vP, 1.0);
          vDistance = length(eye.xyz);
          gl_Position = projectionMatrix * eye;
        }`,
      fragmentShader: `
        varying vec3 vP;
        varying vec3 vN;
        varying float vDistance;
        uniform float uTopo;
        uniform float uContours;
        uniform float uTopDown;
        uniform float uReveal;
        uniform float uMap;
        uniform float uData;
        uniform vec3 uPaper;
        uniform vec3 uPebble;
        uniform vec3 uSoil;
        uniform vec3 uSlope;
        uniform vec3 uRock;
        uniform vec3 uChalk;
        uniform vec3 uContour;

        float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
        float noise(vec2 p) {
          vec2 i = floor(p), f = fract(p);
          f = f * f * (3.0 - 2.0 * f);
          return mix(mix(hash(i), hash(i + vec2(1.0, 0.0)), f.x), mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), f.x), f.y);
        }
        float fbm(vec2 p) {
          float v = 0.0;
          float a = 0.5;
          mat2 rot = mat2(0.80, 0.60, -0.60, 0.80);
          for (int i = 0; i < 4; i++) {
            v += a * noise(p);
            p = rot * p * 2.13;
            a *= 0.5;
          }
          return v;
        }

        void main() {
          // High-frequency geological detail + screen-space normal perturbation
          float f1 = fbm(vP.xz * 2.1);
          float f2 = fbm(vP.xz * 14.0);
          float detail = f1 * 0.55 + f2 * 0.45;
          float bumpVal = detail * 0.6 + noise(vP.xz * 48.0) * 0.4;
          vec3 dN = dFdx(vP) * dFdx(bumpVal) + dFdy(vP) * dFdy(bumpVal);
          vec3 N = normalize(vN - dN * 1.4);

          float slope = 1.0 - clamp(dot(N, vec3(0.0, 1.0, 0.0)), 0.0, 1.0);
          float riverDist = abs(vP.x - sin(vP.z * 0.24) * 1.5);

          // Wet pebble shoreline -> dry-earth/gravel valley -> sedimentary cliff rock strata
          float bankMask = 1.0 - smoothstep(0.45, 1.55, riverDist) * smoothstep(0.16, 0.62, vP.y);
          vec3 earth = mix(uSoil, uSlope, smoothstep(0.55, 2.25, vP.y) * 0.72 + f1 * 0.28);
          vec3 base = mix(earth, uPebble, bankMask * 0.92);

          float strata = 0.82 + 0.18 * sin(vP.y * 14.0 + f1 * 5.2);
          float rockMask = clamp(smoothstep(0.15, 0.48, slope) * 0.94 + smoothstep(2.25, 3.6, vP.y) * 0.58, 0.0, 1.0);
          base = mix(base, uRock * strata, rockMask);
          base = mix(base, uChalk, smoothstep(3.1, 4.15, vP.y) * 0.28);
          base *= 0.82 + bumpVal * 0.30;

          // Soft valley ambient occlusion + daylight raking light (airy architectural contrast)
          float valleyAO = 0.88 + 0.12 * smoothstep(0.08, 1.85, vP.y);
          float rakingLight = 0.66 + max(0.0, dot(N, normalize(vec3(-0.74, 0.52, 0.42)))) * 0.34;
          float planLight = mix(rakingLight, 0.90 + max(0.0, N.y) * 0.10, uTopDown);
          base *= valleyAO * planLight;

          // Ultra-fine crisp topographic contour hairlines
          float minorC = abs(fract(vP.y * 3.0) - 0.5);
          float minorW = fwidth(vP.y * 3.0) * 1.05;
          float minorLine = 1.0 - smoothstep(0.008, 0.008 + minorW, minorC);
          float majorC = abs(fract(vP.y * 1.0) - 0.5);
          float majorW = fwidth(vP.y * 1.0) * 1.2;
          float majorLine = 1.0 - smoothstep(0.012, 0.012 + majorW, majorC);
          float contourBoost = 1.0 + uTopDown * 0.45;
          base = mix(base, uContour, minorLine * (0.07 + uTopo * 0.11) * uContours * contourBoost);
          base = mix(base, uContour * 0.72, majorLine * (0.18 + uTopo * 0.15) * uContours * contourBoost);

          float edgeFog = smoothstep(18.0, 29.0, length(vP.xz * vec2(0.58, 1.0)));
          float distFog = smoothstep(26.0, 54.0, vDistance) * 0.26 * (1.0 - uTopDown);
          float fog = clamp(max(edgeFog, distFog), 0.0, 1.0);
          base = mix(base, uPaper, uData * 0.18);
          gl_FragColor = vec4(mix(uPaper, mix(base, uPaper, fog), uReveal), 1.0);
          #include <colorspace_fragment>
        }`,
      side: THREE.DoubleSide,
    });

    const waterMat = new THREE.ShaderMaterial({
      uniforms: {
        uTime: { value: 0 },
        uDeep: { value: new THREE.Color(SCENE.waterDeep) },
        uShallow: { value: new THREE.Color(SCENE.waterShallow) },
        uHighlight: { value: new THREE.Color("#f8fafc") },
        uSky: { value: new THREE.Color(SCENE.waterSky) },
        uFog: { value: new THREE.Color(SCENE.paper) },
        uOpacity: { value: 0.95 },
      },
      vertexShader: `
        varying vec3 vP;
        varying vec3 vW;
        varying vec2 vUv;
        void main() {
          vP = position;
          vUv = uv;
          vec4 wp = modelMatrix * vec4(position, 1.0);
          vW = wp.xyz;
          gl_Position = projectionMatrix * viewMatrix * wp;
        }`,
      fragmentShader: `
        varying vec3 vP;
        varying vec3 vW;
        varying vec2 vUv;
        uniform float uTime;
        uniform vec3 uDeep;
        uniform vec3 uShallow;
        uniform vec3 uHighlight;
        uniform vec3 uSky;
        uniform vec3 uFog;
        uniform float uOpacity;

        float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
        float noise(vec2 p) {
          vec2 i = floor(p), f = fract(p);
          f = f * f * (3.0 - 2.0 * f);
          return mix(mix(hash(i), hash(i + vec2(1.0, 0.0)), f.x), mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), f.x), f.y);
        }
        float waterFbm(vec2 p) {
          float v = 0.0;
          float a = 0.5;
          mat2 rot = mat2(0.80, 0.60, -0.60, 0.80);
          for (int i = 0; i < 3; i++) {
            v += a * noise(p);
            p = rot * p * 2.07;
            a *= 0.5;
          }
          return v;
        }
        float waterHeight(vec2 p) {
          vec2 flowA = p * 2.4 + vec2(uTime * 0.14, -uTime * 0.11);
          vec2 flowB = p * 4.3 + vec2(-uTime * 0.09, uTime * 0.16);
          return waterFbm(flowA) * 0.6 + waterFbm(flowB) * 0.4;
        }

        void main() {
          // Non-periodic domain-warped fBM normal perturbation (zero plaid/checkerboard tiling)
          vec2 p = vP.xz;
          float eps = 0.05;
          float h0 = waterHeight(p);
          float hx = waterHeight(p + vec2(eps, 0.0));
          float hz = waterHeight(p + vec2(0.0, eps));
          vec3 N = normalize(vec3((h0 - hx) * 1.8, 1.0, (h0 - hz) * 1.8));

          vec3 V = normalize(cameraPosition - vW);
          vec3 L = normalize(vec3(-0.74, 0.52, 0.42));
          float fresnel = pow(1.0 - max(dot(N, V), 0.0), 3.6);
          vec3 R = reflect(-L, N);
          float spec = pow(max(dot(R, V), 0.0), 140.0);

          float bankDist = abs(vUv.y - 0.5) * 2.0;
          vec3 col = mix(uDeep, uShallow, smoothstep(0.16, 0.94, bankDist) * 0.70);
          col = mix(col, uSky, fresnel * 0.34);
          col += uHighlight * spec * 0.55;

          float edgeFog = smoothstep(14.0, 21.8, length(vP.xz * vec2(0.84, 1.0)));
          col = mix(col, uFog, edgeFog);
          gl_FragColor = vec4(col, uOpacity * (1.0 - edgeFog * 0.8));
          #include <colorspace_fragment>
        }`,
      transparent: true,
      side: THREE.DoubleSide,
    });

    return {
      geo,
      river,
      bridgeRoad,
      groundRoad,
      roadShoulder,
      roadEdges,
      bridgeEdges,
      roadLine,
      line,
      railA,
      railB,
      pipeGeo,
      alt,
      edge,
      damBody,
      reservoir,
      waterBoundary,
      mat,
      waterMat,
    };
  }, []);

  useEffect(() => {
    settleUntil.current = performance.now() + 4200;
    invalidate();
  }, [state, invalidate]);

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
    if (introStart.current === null) introStart.current = clock.elapsedTime;
    const elapsed = clock.elapsedTime - introStart.current;
    const intro = state.stage === 5 || state.reduced ? 1 : smooth01(Math.min(1, elapsed / 2));
    const frameDelta = Math.min(delta, 0.1);
    const ease = state.reduced ? 1 : 1 - Math.exp(-frameDelta * 2.8);
    if (!state.reduced && !state.paused) ambientTime.current += frameDelta;
    const s = state.stage;
    const poses: Record<number, number[]> = {
      0: [12, 11, 17, 47],
      1: [0, 70, 0.1, 27],
      2: [14, 34, 24, 34],
      3: [9, 18, 17, 42],
      4: [3, 9, 24, 43],
      5: [8.5, 7.6, 17.5, 36],
      6: [1, 14, 28, 44],
      7: [17, 19, 24, 43],
      12: [16, 15, 24, 47],
    };
    const inspectionPoses = [
      [4.2, 9.6, 19.2, 36],
      [8.5, 7.6, 17.5, 36],
      [4.8, 8.8, 17.8, 36],
      [6.8, 7.8, -15.5, 36],
    ];
    const explorerPose = state.structuralView ? inspectionPoses[state.system] : [5, 15, 24, 40];
    const current = state.topDown ? [0, 32, 2.5, 42] : s === 5 ? explorerPose : (poses[s] ?? poses[7]);
    const previous = state.storytelling ? (poses[Math.max(0, s - 1)] ?? current) : current;
    const transition = state.storytelling ? smooth01(state.progress / 0.42) : 1;
    const [x, y, z, fov] = current.map((v, i) => THREE.MathUtils.lerp(previous[i], v, transition));
    const drift = state.reduced || state.paused ? 0 : Math.sin(ambientTime.current * 0.1) * 0.16;
    targetCamera.set(
      x + (state.reduced ? 0 : pointer.current.x * 0.45) + drift,
      y,
      z + (state.reduced ? 0 : pointer.current.y * 0.3)
    );
    camera.position.lerp(targetCamera, ease);
    if (state.topDown) {
      targetLook.set(-2.5, 0.5, 0);
    } else if (s === 5) {
      targetLook.set(
        state.system === 3 ? -3.1 : -2.2,
        state.system === 1 ? 2.0 : 1.1,
        state.system === 0 ? 4.5 : 0.2
      );
    } else {
      targetLook.set(s === 7 ? -1 : s === 0 || s === 12 ? -5 : -3, 1, 0);
    }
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
        s === 1 ? 0 : s === 2 ? transition : s === 3 ? 0.65 : s === 6 || s === 7 ? 0.4 : 0.25,
        ease
      );
      material.uniforms.uContours.value = THREE.MathUtils.lerp(
        material.uniforms.uContours.value,
        s === 5 && state.contours === false ? 0 : 1,
        ease
      );
      material.uniforms.uTopDown.value = THREE.MathUtils.lerp(material.uniforms.uTopDown.value, state.topDown ? 1 : 0, ease);
      material.uniforms.uMap.value = THREE.MathUtils.lerp(material.uniforms.uMap.value, s === 1 ? transition : 0, ease);
      material.uniforms.uData.value = THREE.MathUtils.lerp(material.uniforms.uData.value, s === 6 ? 1 : 0, ease);
      material.uniforms.uRoad.value = THREE.MathUtils.lerp(material.uniforms.uRoad.value, s === 5 && state.system === 0 ? 1 : 0, ease);
      material.uniforms.uBridge.value = THREE.MathUtils.lerp(
        material.uniforms.uBridge.value,
        (s >= 4 && s !== 5) || (s === 5 && state.system === 1) ? 1 : 0,
        ease
      );
      material.uniforms.uReveal.value = intro;
      ground.current.visible = state.terrain;
      const relief = s === 1 ? THREE.MathUtils.lerp(1, 0.14, transition) : s === 2 ? THREE.MathUtils.lerp(0.14, 1, transition) : 1;
      ground.current.scale.y = THREE.MathUtils.lerp(ground.current.scale.y, relief, ease);
    }

    const assemblyTarget = s === 0 ? 1 : s < 4 ? 0 : s === 4 ? state.progress : 1;
    assemblyProgress.current = state.reduced ? assemblyTarget : THREE.MathUtils.lerp(assemblyProgress.current, assemblyTarget, ease);
    const assembled = assemblyProgress.current;
    const type = s === 5 ? state.system : 1;
    [road, bridge, pipe, dam].forEach((ref, i) => {
      if (!ref.current) return;
      const target = (s === 5 || s >= 4 || s === 0) && state.structure && i === type ? assembled : 0;
      const rawReveal = THREE.MathUtils.lerp(
        ref.current.userData.reveal ?? 0,
        target > 0 ? 1 : 0,
        state.reduced ? 1 : 1 - Math.exp(-frameDelta * 5.2)
      );
      const reveal = target === 0 && rawReveal < 0.04 ? 0 : rawReveal;
      ref.current.userData.reveal = reveal;
      ref.current.scale.y = 1;
      ref.current.visible = reveal > 0.008;
      if (!ref.current.userData.fadeMaterials) {
        const fadeMaterials = new Set<THREE.Material>();
        ref.current.traverse((child) => {
          if (child instanceof THREE.Mesh && !(child.material instanceof THREE.ShaderMaterial)) {
            (Array.isArray(child.material) ? child.material : [child.material]).forEach((m) => fadeMaterials.add(m));
          }
        });
        ref.current.userData.fadeMaterials = Array.from(fadeMaterials);
      }
      (ref.current.userData.fadeMaterials as THREE.Material[]).forEach((material) => {
        material.userData.baseOpacity ??= material.opacity;
        material.transparent = true;
        material.opacity = material.userData.baseOpacity * reveal;
        material.depthWrite = reveal > 0.5;
      });
    });

    if (bridgeDeck.current) {
      bridgeDeck.current.visible = assembled > 0.43;
      const deckReveal = smooth01((assembled - 0.43) / 0.38);
      bridgeDeck.current.children.forEach((child) => {
        if (child instanceof THREE.Mesh) child.geometry.setDrawRange(0, Math.floor(deckReveal * 179) * 6);
      });
    }
    if (bridgeDetail.current) bridgeDetail.current.visible = assembled > 0.82;
    if (s === 12 && finalStart.current === null) finalStart.current = clock.elapsedTime;
    if (s !== 12) finalStart.current = null;
    const finalElapsed = finalStart.current === null ? 0 : clock.elapsedTime - finalStart.current;
    const overlays = sceneOverlayVisibility(state, elapsed, finalElapsed);
    if (alignment.current) {
      const material = alignment.current.material as THREE.MeshBasicMaterial;
      material.opacity = THREE.MathUtils.lerp(material.opacity, s === 0 ? 0.3 : s === 3 ? smooth01((state.progress - 0.3) / 0.4) : s >= 4 ? 1 : 0, ease);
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
      nodes.current.visible = overlays.nodes && s !== 5;
      nodes.current.scale.y = ground.current?.scale.y ?? 1;
    }
    if (riverMesh.current) riverMesh.current.visible = state.hydrology;
    if ((!state.paused && !state.reduced) || (!state.reduced && elapsed < 5) || performance.now() < settleUntil.current) invalidate();
  });

  return (
    <>
      <hemisphereLight args={["#dbeafe", "#4a4640", 0.28]} />
      <directionalLight
        position={[-15, 9.5, 9]}
        intensity={2.25}
        color="#fff5e4"
        castShadow
        shadow-mapSize={[2048, 2048]}
        shadow-bias={-0.0004}
        shadow-camera-left={-16}
        shadow-camera-right={16}
        shadow-camera-top={16}
        shadow-camera-bottom={-16}
        shadow-camera-near={1}
        shadow-camera-far={50}
      />
      <directionalLight position={[12, 8, -12]} intensity={0.25} color="#cbd5e1" />
      <mesh ref={ground} geometry={resources.geo} material={resources.mat} />
      <mesh geometry={resources.geo} position={[0, 0.006, 0]} receiveShadow visible={state.terrain}>
        <shadowMaterial transparent opacity={0.18} color="#334155" />
      </mesh>
      <mesh ref={riverMesh} geometry={resources.river} material={resources.waterMat} />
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
      <group ref={road} scale={[1, 0.001, 1]}>
        <RoadStructure />
        <mesh geometry={resources.roadShoulder} receiveShadow>
          <meshStandardMaterial
            color={SCENE.footing}
            metalness={0.04}
            roughness={0.9}
            map={concreteTex?.map ?? null}
            normalMap={concreteTex?.normalMap ?? null}
            normalScale={new THREE.Vector2(1.1, 1.1)}
            roughnessMap={concreteTex?.roughnessMap ?? null}
            side={THREE.DoubleSide}
          />
        </mesh>
        <mesh geometry={resources.groundRoad} receiveShadow>
          <meshStandardMaterial
            color={SCENE.asphalt}
            roughness={0.9}
            map={asphaltTex?.map ?? null}
            normalMap={asphaltTex?.normalMap ?? null}
            roughnessMap={asphaltTex?.roughnessMap ?? null}
            side={THREE.DoubleSide}
          />
        </mesh>
        <mesh geometry={resources.roadLine}>
          <meshBasicMaterial color={SCENE.teal} side={THREE.DoubleSide} />
        </mesh>
        {resources.roadEdges.map((g, i) => (
          <mesh key={i} geometry={g}>
            <meshBasicMaterial color={SCENE.concreteEdge} side={THREE.DoubleSide} />
          </mesh>
        ))}
      </group>
      <group ref={bridge} scale={[1, 0.001, 1]}>
        <group ref={bridgeDeck}>
          <mesh geometry={resources.bridgeRoad} castShadow receiveShadow>
            <meshStandardMaterial
              color={SCENE.asphalt}
              roughness={0.9}
              map={asphaltTex?.map ?? null}
              normalMap={asphaltTex?.normalMap ?? null}
              roughnessMap={asphaltTex?.roughnessMap ?? null}
              side={THREE.DoubleSide}
            />
          </mesh>
          <group ref={bridgeDetail}>
            <BridgeDetails />
            <BridgeStructure />
          </group>
          {[resources.railA, resources.railB].map((geo, i) => (
            <mesh geometry={geo} key={i} castShadow>
              <meshStandardMaterial
                color={SCENE.hardware}
                metalness={0.8}
                roughness={0.34}
                map={hardwareTex?.map ?? null}
                normalMap={hardwareTex?.normalMap ?? null}
                roughnessMap={hardwareTex?.roughnessMap ?? null}
                side={THREE.DoubleSide}
              />
            </mesh>
          ))}
          {resources.bridgeEdges.map((g, i) => (
            <mesh key={i} geometry={g}>
              <meshBasicMaterial color={SCENE.concreteEdge} side={THREE.DoubleSide} />
            </mesh>
          ))}
        </group>
      </group>
      <group ref={pipe} scale={[1, 0.001, 1]}>
        <PipelineStructure />
        <mesh geometry={resources.pipeGeo} castShadow receiveShadow>
          <meshStandardMaterial
            color={SCENE.steel}
            roughness={0.34}
            metalness={0.8}
            map={steelTex?.map ?? null}
            normalMap={steelTex?.normalMap ?? null}
            roughnessMap={steelTex?.roughnessMap ?? null}
          />
        </mesh>
      </group>
      <group ref={dam} scale={[1, 0.001, 1]}>
        <DamStructure />
        <mesh geometry={resources.damBody} castShadow receiveShadow>
          <meshStandardMaterial
            color={SCENE.concrete}
            metalness={0.04}
            roughness={0.86}
            map={concreteTex?.map ?? null}
            normalMap={concreteTex?.normalMap ?? null}
            normalScale={new THREE.Vector2(1.2, 1.2)}
            roughnessMap={concreteTex?.roughnessMap ?? null}
          />
        </mesh>
        <group visible={state.hydrology && state.system === 3}>
          <mesh geometry={resources.reservoir} material={resources.waterMat} />
          {resources.waterBoundary.map((g, i) => (
            <mesh key={i} geometry={g}>
              <meshBasicMaterial color={SCENE.waterEdge} transparent opacity={0.4} side={THREE.DoubleSide} />
            </mesh>
          ))}
        </group>
      </group>
      <mesh ref={alignment} geometry={resources.line} position={[0, 0.05, 0]}>
        <meshBasicMaterial color={SCENE.teal} transparent opacity={0} side={THREE.DoubleSide} />
      </mesh>
      <group ref={nodes}>
        {[
          [-10, 2],
          [-5, -6],
          [7, 5],
          [11, -5],
        ].map(([x, z], i) => (
          <group key={i} position={[x, height(x, z) + 0.08, z]}>
            <mesh rotation={[-Math.PI / 2, 0, 0]}>
              <ringGeometry args={[0.15, 0.18, 24]} />
              <meshBasicMaterial color={SCENE.teal} side={THREE.DoubleSide} />
            </mesh>
            <mesh>
              <sphereGeometry args={[0.04, 8, 8]} />
              <meshBasicMaterial color={SCENE.teal} />
            </mesh>
          </group>
        ))}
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
        dpr={[1, 1.5]}
        camera={{ position: [8.5, 7.6, 17.5], fov: 36, near: 0.1, far: 120 }}
        gl={{
          antialias: true,
          alpha: true,
          powerPreference: "high-performance",
          toneMapping: THREE.ACESFilmicToneMapping,
          toneMappingExposure: 0.92,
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
