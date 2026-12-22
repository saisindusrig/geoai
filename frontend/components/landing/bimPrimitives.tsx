"use client";

import { useEffect, useLayoutEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { SCENE } from "./scene-theme";
import { getMaterialTextures, type PbrTextureKind } from "./scene-textures";
import { buildChamferedBlockGeometry } from "./sculptedGeometries";

export type Point = [number, number, number];
export type Member = { center: Point; size: Point; rotation?: Point };

/** Oriented 3D structural member connecting point A to point B. */
export function beam(a: Point, b: Point, width: number, depth = width): Member {
  const start = new THREE.Vector3(...a);
  const end = new THREE.Vector3(...b);
  const direction = end.clone().sub(start);
  const len = Math.max(0.0001, direction.length());
  const rotation = new THREE.Euler().setFromQuaternion(
    new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), direction.clone().divideScalar(len))
  );
  return {
    center: start.add(end).multiplyScalar(0.5).toArray() as Point,
    size: [width, len, depth],
    rotation: [rotation.x, rotation.y, rotation.z],
  };
}

/** Cached PBR texture set hook for clean architectural concrete, steel, asphalt, and hardware. */
export function usePbrProps(kind: PbrTextureKind, color: string, metalness = 0.04, roughness = 0.84) {
  const pbr = useMemo(() => getMaterialTextures(kind), [kind]);
  const ns = metalness > 0.3 ? 0.32 : 0.48;
  return {
    color,
    metalness,
    roughness,
    map: pbr?.map ?? null,
    normalMap: pbr?.normalMap ?? null,
    normalScale: new THREE.Vector2(ns, ns),
    roughnessMap: pbr?.roughnessMap ?? null,
  };
}

/** Single custom BufferGeometry mesh with automatic crisp technical CAD crease outlines. */
export function CadSolid({
  geometry,
  color = SCENE.concrete,
  textureKind = "concrete",
  metalness = 0.04,
  roughness = 0.84,
  edgeColor = SCENE.cadLine,
  edgeOpacity = 0.34,
  thresholdAngle = 22,
  position,
  rotation,
  castShadow = true,
  receiveShadow = true,
}: {
  geometry: THREE.BufferGeometry;
  color?: string;
  textureKind?: PbrTextureKind;
  metalness?: number;
  roughness?: number;
  edgeColor?: string;
  edgeOpacity?: number;
  thresholdAngle?: number;
  position?: Point;
  rotation?: Point;
  castShadow?: boolean;
  receiveShadow?: boolean;
}) {
  const matProps = usePbrProps(textureKind, color, metalness, roughness);
  const edgesGeo = useMemo(() => new THREE.EdgesGeometry(geometry, thresholdAngle), [geometry, thresholdAngle]);
  useEffect(() => () => edgesGeo.dispose(), [edgesGeo]);

  return (
    <group position={position} rotation={rotation}>
      <mesh geometry={geometry} castShadow={castShadow} receiveShadow={receiveShadow}>
        <meshStandardMaterial {...matProps} polygonOffset polygonOffsetFactor={1} polygonOffsetUnits={1} />
      </mesh>
      <lineSegments geometry={edgesGeo}>
        <lineBasicMaterial color={edgeColor} transparent opacity={edgeOpacity} />
      </lineSegments>
    </group>
  );
}

const UNIT_BOX_EDGES: [Point, Point][] = [
  [[-0.5, -0.5, -0.5], [0.5, -0.5, -0.5]],
  [[0.5, -0.5, -0.5], [0.5, -0.5, 0.5]],
  [[0.5, -0.5, 0.5], [-0.5, -0.5, 0.5]],
  [[-0.5, -0.5, 0.5], [-0.5, -0.5, -0.5]],
  [[-0.5, 0.5, -0.5], [0.5, 0.5, -0.5]],
  [[0.5, 0.5, -0.5], [0.5, 0.5, 0.5]],
  [[0.5, 0.5, 0.5], [-0.5, 0.5, 0.5]],
  [[-0.5, 0.5, 0.5], [-0.5, 0.5, -0.5]],
  [[-0.5, -0.5, -0.5], [-0.5, 0.5, -0.5]],
  [[0.5, -0.5, -0.5], [0.5, 0.5, -0.5]],
  [[0.5, -0.5, 0.5], [0.5, 0.5, 0.5]],
  [[-0.5, -0.5, 0.5], [-0.5, 0.5, 0.5]],
];

/** Instanced box members + merged 1-draw-call CAD vector edge outlines across all boxes. */
export function CadBoxes({
  items,
  color = SCENE.concrete,
  metalness = 0.04,
  roughness = 0.84,
  textureKind = "concrete",
  edges = true,
  edgeColor = SCENE.cadLine,
  edgeOpacity = 0.28,
  castShadow = true,
  receiveShadow = true,
}: {
  items: Member[];
  color?: string;
  metalness?: number;
  roughness?: number;
  textureKind?: PbrTextureKind;
  edges?: boolean;
  edgeColor?: string;
  edgeOpacity?: number;
  castShadow?: boolean;
  receiveShadow?: boolean;
}) {
  const ref = useRef<THREE.InstancedMesh>(null);
  const matProps = usePbrProps(textureKind, color, metalness, roughness);

  useLayoutEffect(() => {
    if (!ref.current || items.length === 0) return;
    const transform = new THREE.Object3D();
    items.forEach((item, i) => {
      transform.position.set(...item.center);
      transform.scale.set(...item.size);
      transform.rotation.set(...(item.rotation ?? [0, 0, 0]));
      transform.updateMatrix();
      ref.current?.setMatrixAt(i, transform.matrix);
    });
    ref.current.instanceMatrix.needsUpdate = true;
    ref.current.computeBoundingSphere();
  }, [items]);

  const mergedEdges = useMemo(() => {
    if (!edges || items.length === 0) return null;
    const positions = new Float32Array(items.length * 12 * 6);
    const transform = new THREE.Object3D();
    const va = new THREE.Vector3();
    const vb = new THREE.Vector3();
    let ptr = 0;
    for (const item of items) {
      transform.position.set(...item.center);
      transform.scale.set(...item.size);
      transform.rotation.set(...(item.rotation ?? [0, 0, 0]));
      transform.updateMatrix();
      for (const [pa, pb] of UNIT_BOX_EDGES) {
        va.set(...pa).applyMatrix4(transform.matrix);
        vb.set(...pb).applyMatrix4(transform.matrix);
        positions[ptr++] = va.x;
        positions[ptr++] = va.y;
        positions[ptr++] = va.z;
        positions[ptr++] = vb.x;
        positions[ptr++] = vb.y;
        positions[ptr++] = vb.z;
      }
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.BufferAttribute(positions, 3));
    return geo;
  }, [items, edges]);

  useEffect(() => () => mergedEdges?.dispose(), [mergedEdges]);

  if (items.length === 0) return null;

  return (
    <group>
      <instancedMesh ref={ref} args={[undefined, undefined, items.length]} castShadow={castShadow} receiveShadow={receiveShadow}>
        <boxGeometry />
        <meshStandardMaterial {...matProps} polygonOffset polygonOffsetFactor={1} polygonOffsetUnits={1} />
      </instancedMesh>
      {mergedEdges && (
        <lineSegments geometry={mergedEdges}>
          <lineBasicMaterial color={edgeColor} transparent opacity={edgeOpacity} />
        </lineSegments>
      )}
    </group>
  );
}

/** Instanced cylindrical/prismatic members (stay cables, rebar bars, tendon ducts, bored piles, tapered shafts). */
export function TaperedMembers({
  items,
  color,
  metalness = 0.04,
  roughness = 0.82,
  textureKind = "concrete",
  topScale = 1,
  radialSegments = 10,
  edges = false,
  edgeColor = SCENE.cadLine,
  edgeOpacity = 0.24,
  castShadow = true,
  receiveShadow = true,
}: {
  items: Member[];
  color: string;
  metalness?: number;
  roughness?: number;
  textureKind?: PbrTextureKind;
  topScale?: number;
  radialSegments?: number;
  edges?: boolean;
  edgeColor?: string;
  edgeOpacity?: number;
  castShadow?: boolean;
  receiveShadow?: boolean;
}) {
  const ref = useRef<THREE.InstancedMesh>(null);
  const matProps = usePbrProps(textureKind, color, metalness, roughness);

  useLayoutEffect(() => {
    if (!ref.current || items.length === 0) return;
    const transform = new THREE.Object3D();
    items.forEach((item, i) => {
      transform.position.set(...item.center);
      transform.scale.set(...item.size);
      transform.rotation.set(...(item.rotation ?? [0, 0, 0]));
      transform.updateMatrix();
      ref.current?.setMatrixAt(i, transform.matrix);
    });
    ref.current.instanceMatrix.needsUpdate = true;
    ref.current.computeBoundingSphere();
  }, [items]);

  const prismEdges = useMemo(() => {
    if (!edges || items.length === 0) return null;
    const baseCyl = new THREE.CylinderGeometry(0.5 * topScale, 0.5, 1, radialSegments);
    const unitEdges = new THREE.EdgesGeometry(baseCyl, 14);
    baseCyl.dispose();
    const unitAttr = unitEdges.attributes.position;
    const positions = new Float32Array(items.length * unitAttr.count * 3);
    const transform = new THREE.Object3D();
    const v = new THREE.Vector3();
    let ptr = 0;
    for (const item of items) {
      transform.position.set(...item.center);
      transform.scale.set(...item.size);
      transform.rotation.set(...(item.rotation ?? [0, 0, 0]));
      transform.updateMatrix();
      for (let k = 0; k < unitAttr.count; k++) {
        v.fromBufferAttribute(unitAttr, k).applyMatrix4(transform.matrix);
        positions[ptr++] = v.x;
        positions[ptr++] = v.y;
        positions[ptr++] = v.z;
      }
    }
    unitEdges.dispose();
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.BufferAttribute(positions, 3));
    return geo;
  }, [items, edges, topScale, radialSegments]);

  useEffect(() => () => prismEdges?.dispose(), [prismEdges]);

  if (items.length === 0) return null;

  return (
    <group>
      <instancedMesh ref={ref} args={[undefined, undefined, items.length]} castShadow={castShadow} receiveShadow={receiveShadow}>
        <cylinderGeometry args={[0.5 * topScale, 0.5, 1, radialSegments]} />
        <meshStandardMaterial {...matProps} polygonOffset polygonOffsetFactor={1} polygonOffsetUnits={1} />
      </instancedMesh>
      {prismEdges && (
        <lineSegments geometry={prismEdges}>
          <lineBasicMaterial color={edgeColor} transparent opacity={edgeOpacity} />
        </lineSegments>
      )}
    </group>
  );
}

/** Translucent emerald-teal BIM X-Ray volume + sharp wireframe edges for structural cutaway zones. */
export function XRayVolume({
  geometry,
  position,
  rotation,
  opacity = 0.22,
  wireOpacity = 0.85,
  color = SCENE.xrayShell,
  wireColor = SCENE.xrayWire,
}: {
  geometry: THREE.BufferGeometry;
  position?: Point;
  rotation?: Point;
  opacity?: number;
  wireOpacity?: number;
  color?: string;
  wireColor?: string;
}) {
  const edges = useMemo(() => new THREE.EdgesGeometry(geometry, 14), [geometry]);
  useEffect(() => () => edges.dispose(), [edges]);

  return (
    <group position={position} rotation={rotation}>
      <mesh geometry={geometry} renderOrder={4}>
        <meshStandardMaterial
          color={color}
          roughness={0.18}
          metalness={0.1}
          transparent
          opacity={opacity}
          depthWrite={false}
          side={THREE.DoubleSide}
        />
      </mesh>
      <lineSegments geometry={edges} renderOrder={5}>
        <lineBasicMaterial color={wireColor} transparent opacity={wireOpacity} />
      </lineSegments>
    </group>
  );
}

/** Convenience translucent X-Ray rectangular box shell. */
export function XRayBox({
  center,
  size,
  rotation,
  opacity = 0.22,
}: {
  center: Point;
  size: Point;
  rotation?: Point;
  opacity?: number;
}) {
  const geo = useMemo(() => new THREE.BoxGeometry(size[0], size[1], size[2]), [size]);
  useEffect(() => () => geo.dispose(), [geo]);
  return <XRayVolume geometry={geo} position={center} rotation={rotation} opacity={opacity} />;
}

/** Build 3D rebar cage members (longitudinal bars + closed transverse stirrup loops) inside an oriented box. */
export function buildRebarCageMembers(
  center: Point,
  size: Point,
  nx = 4,
  ny = 3,
  nz = 5,
  barRadius = 0.016,
  rotation: Point = [0, 0, 0]
): Member[] {
  const members: Member[] = [];
  const [sx, sy, sz] = size;
  const hx = sx * 0.44;
  const hy = sy * 0.44;
  const hz = sz * 0.44;

  const euler = new THREE.Euler(...rotation);
  const origin = new THREE.Vector3(...center);
  const toWorld = (lx: number, ly: number, lz: number): Point => {
    const v = new THREE.Vector3(lx, ly, lz).applyEuler(euler).add(origin);
    return [v.x, v.y, v.z];
  };

  // Longitudinal X bars along perimeter
  for (let iy = 0; iy < ny; iy++) {
    const ly = ny === 1 ? 0 : -hy + (2 * hy * iy) / (ny - 1);
    for (let iz = 0; iz < nz; iz++) {
      const lz = nz === 1 ? 0 : -hz + (2 * hz * iz) / (nz - 1);
      if (iy > 0 && iy < ny - 1 && iz > 0 && iz < nz - 1) continue;
      members.push(beam(toWorld(-hx, ly, lz), toWorld(hx, ly, lz), barRadius));
    }
  }

  // Transverse stirrup hoops at X stations
  for (let ix = 0; ix < nx; ix++) {
    const lx = nx === 1 ? 0 : -hx + (2 * hx * ix) / (nx - 1);
    const c0 = toWorld(lx, -hy, -hz);
    const c1 = toWorld(lx, -hy, hz);
    const c2 = toWorld(lx, hy, hz);
    const c3 = toWorld(lx, hy, -hz);
    const r = barRadius * 0.82;
    members.push(beam(c0, c1, r), beam(c1, c2, r), beam(c2, c3, r), beam(c3, c0, r));
  }

  return members;
}

/** Complete subsurface excavated foundation pit + half-cutaway X-Ray pile cap + deep bored piles with spiral rebar cages. */
export function BoredPileFoundation({
  center,
  capSize = [1.5, 0.42, 2.1],
  pileCountX = 2,
  pileCountZ = 3,
  pileDepth = 1.35,
  pileRadius = 0.13,
  rotationY = 0,
}: {
  center: Point;
  capSize?: Point;
  pileCountX?: number;
  pileCountZ?: number;
  pileDepth?: number;
  pileRadius?: number;
  rotationY?: number;
}) {
  const [cx, cy, cz] = center;
  const [sx, sy, sz] = capSize;

  const {
    solidCapGeo,
    solidPedestalGeo,
    blindingPadGeo,
    walerBeams,
    pitFloorGeo,
    pitWallGeo,
    pitRimGeo,
    xrayPilesGeo,
    solidPiles,
    rebarBars,
    dowelTips,
    tinLinesGeo,
  } = useMemo(() => {
    // Rear (-Z) half of pile cap is sculpted chamfered concrete + beveled pedestal plinth; front (+Z) half is translucent X-Ray

    // Octagonal excavated cofferdam socket pit around the pile cap
    const rx = sx * 0.78;
    const rz = sz * 0.74;
    const pitShape = new THREE.Shape();
    const pitPts: [number, number][] = [
      [-rx, -rz * 0.65],
      [-rx * 0.62, -rz],
      [rx * 0.68, -rz],
      [rx, -rz * 0.58],
      [rx, rz * 0.64],
      [rx * 0.64, rz],
      [-rx * 0.66, rz],
      [-rx, rz * 0.62],
    ];
    pitShape.moveTo(pitPts[0][0], pitPts[0][1]);
    for (let i = 1; i < pitPts.length; i++) pitShape.lineTo(pitPts[i][0], pitPts[i][1]);
    pitShape.closePath();

    const floorGeo = new THREE.ShapeGeometry(pitShape);
    floorGeo.rotateX(-Math.PI / 2);

    // Shored cofferdam perimeter wall panels + steel waler ring beam around excavation crest
    const wallHeight = Math.min(0.62, pileDepth * 0.48);
    const wallPositions: number[] = [];
    const wallIndices: number[] = [];
    const walers: Member[] = [];
    const rimPositions: number[] = [];
    const tinPositions: number[] = [];
    for (let i = 0; i < pitPts.length; i++) {
      const [x1, z1] = pitPts[i];
      const [x2, z2] = pitPts[(i + 1) % pitPts.length];
      rimPositions.push(x1, 0.02, z1, x2, 0.02, z2);
      rimPositions.push(x1, wallHeight, z1, x2, wallHeight, z2);
      rimPositions.push(x1, 0.02, z1, x1, wallHeight, z1);

      const baseIdx = i * 4;
      wallPositions.push(x1, 0.02, z1, x2, 0.02, z2, x2, wallHeight, z2, x1, wallHeight, z1);
      wallIndices.push(baseIdx, baseIdx + 1, baseIdx + 2, baseIdx, baseIdx + 2, baseIdx + 3);

      walers.push(
        beam([x1, wallHeight, z1], [x2, wallHeight, z2], 0.06, 0.06),
        beam([x1, wallHeight * 0.48, z1], [x2, wallHeight * 0.48, z2], 0.042, 0.042)
      );

      // Vertical interlocking corrugated steel sheet-pile ribs along each cofferdam wall face
      for (const frac of [0.1, 0.26, 0.42, 0.58, 0.74, 0.9]) {
        const rxWall = THREE.MathUtils.lerp(x1, x2, frac);
        const rzWall = THREE.MathUtils.lerp(z1, z2, frac);
        walers.push({ center: [rxWall, wallHeight * 0.54, rzWall], size: [0.032, wallHeight + 0.14, 0.048] });
      }
      // Corner diagonal steel raker strut braces inside waler ring
      if (i % 2 === 0) {
        const [x3, z3] = pitPts[(i + 2) % pitPts.length];
        const sA: Point = [THREE.MathUtils.lerp(x1, x2, 0.55), wallHeight - 0.02, THREE.MathUtils.lerp(z1, z2, 0.55)];
        const sB: Point = [THREE.MathUtils.lerp(x2, x3, 0.45), wallHeight - 0.02, THREE.MathUtils.lerp(z2, z3, 0.45)];
        walers.push(beam(sA, sB, 0.038, 0.038));
      }

      // Outer TIN survey triangles radiating from excavation rim
      const ox = x1 * 1.48;
      const oz = z1 * 1.44;
      const ox2 = x2 * 1.48;
      const oz2 = z2 * 1.44;
      tinPositions.push(x1, 0.025, z1, ox, 0.055, oz);
      tinPositions.push(ox, 0.055, oz, x2, 0.025, z2);
      tinPositions.push(ox, 0.055, oz, ox2, 0.055, oz2);
    }
    const wallGeo = new THREE.BufferGeometry();
    wallGeo.setAttribute("position", new THREE.Float32BufferAttribute(wallPositions, 3));
    wallGeo.setIndex(wallIndices);
    wallGeo.computeVertexNormals();

    const rimGeo = new THREE.BufferGeometry();
    rimGeo.setAttribute("position", new THREE.Float32BufferAttribute(rimPositions, 3));

    const tinGeo = new THREE.BufferGeometry();
    tinGeo.setAttribute("position", new THREE.Float32BufferAttribute(tinPositions, 3));

    const sPiles: Member[] = [];
    const bars: Member[] = [];
    const tips: Point[] = [];
    const xrayCylinders: THREE.BufferGeometry[] = [];

    // Dense 3D pile-cap rebar mat in X-Ray front (+Z) half + vertical column/pier starter dowels
    bars.push(...buildRebarCageMembers([0, 0, sz * 0.25], [sx * 0.92, sy * 0.86, sz * 0.46], 6, 3, 4, 0.015));
    for (let dx = -sx * 0.32; dx <= sx * 0.33; dx += sx * 0.32) {
      for (const dz of [sz * 0.14, sz * 0.34]) {
        bars.push(beam([dx, -sy * 0.3, dz], [dx, sy * 0.5 + 0.22, dz], 0.015));
      }
    }
    tips.push([-sx * 0.32, sy * 0.5 + 0.23, sz * 0.34], [sx * 0.32, sy * 0.5 + 0.23, sz * 0.34]);

    for (let ix = 0; ix < pileCountX; ix++) {
      const px = pileCountX === 1 ? 0 : -sx * 0.3 + (sx * 0.6 * ix) / (pileCountX - 1);
      for (let iz = 0; iz < pileCountZ; iz++) {
        const pz = pileCountZ === 1 ? 0 : -sz * 0.34 + (sz * 0.68 * iz) / (pileCountZ - 1);
        const isXrayPile = pz > 0.02 || (iz === pileCountZ - 1 && ix === pileCountX - 1);
        const pileCenterY = -sy * 0.5 - pileDepth * 0.5;
        if (!isXrayPile) {
          sPiles.push(
            { center: [px, pileCenterY, pz], size: [pileRadius * 2, pileDepth, pileRadius * 2] },
            // Enlarged under-reamed bedrock pile-shoe bell at shaft base
            { center: [px, -sy * 0.5 - pileDepth + 0.08, pz], size: [pileRadius * 2.55, 0.16, pileRadius * 2.55] }
          );
        } else {
          const cGeo = new THREE.CylinderGeometry(pileRadius, pileRadius * 0.94, pileDepth, 14);
          cGeo.translate(px, pileCenterY, pz);
          xrayCylinders.push(cGeo);

          // 8 vertical rebar bars + 9-turn helical spiral confinement rings inside X-Ray bored pile
          const rCage = pileRadius * 0.74;
          for (let b = 0; b < 8; b++) {
            const ang = (b / 8) * Math.PI * 2;
            const bx = px + Math.cos(ang) * rCage;
            const bz = pz + Math.sin(ang) * rCage;
            bars.push(beam([bx, -sy * 0.5 - pileDepth + 0.04, bz], [bx, sy * 0.44, bz], 0.014));
          }
          const turns = 9;
          const segsPerTurn = 8;
          const totalSegs = turns * segsPerTurn;
          for (let s = 0; s < totalSegs; s++) {
            const t0 = s / totalSegs;
            const t1 = (s + 1) / totalSegs;
            const a0 = t0 * turns * Math.PI * 2;
            const a1 = t1 * turns * Math.PI * 2;
            const y0 = -sy * 0.5 - pileDepth * (0.95 - t0 * 0.9);
            const y1 = -sy * 0.5 - pileDepth * (0.95 - t1 * 0.9);
            bars.push(
              beam(
                [px + Math.cos(a0) * rCage, y0, pz + Math.sin(a0) * rCage],
                [px + Math.cos(a1) * rCage, y1, pz + Math.sin(a1) * rCage],
                0.0105
              )
            );
          }
        }
      }
    }

    // Merge X-Ray pile cylinders into one geometry
    let mergedXray: THREE.BufferGeometry | null = null;
    if (xrayCylinders.length > 0) {
      let totalVerts = 0;
      let totalIdx = 0;
      for (const g of xrayCylinders) {
        totalVerts += g.attributes.position.count;
        totalIdx += g.index ? g.index.count : 0;
      }
      const posArr = new Float32Array(totalVerts * 3);
      const normArr = new Float32Array(totalVerts * 3);
      const idxArr = new Uint16Array(totalIdx);
      let vOff = 0;
      let iOff = 0;
      for (const g of xrayCylinders) {
        posArr.set(g.attributes.position.array as Float32Array, vOff * 3);
        normArr.set(g.attributes.normal.array as Float32Array, vOff * 3);
        if (g.index) {
          for (let k = 0; k < g.index.count; k++) idxArr[iOff + k] = g.index.getX(k) + vOff;
          iOff += g.index.count;
        }
        vOff += g.attributes.position.count;
        g.dispose();
      }
      mergedXray = new THREE.BufferGeometry();
      mergedXray.setAttribute("position", new THREE.BufferAttribute(posArr, 3));
      mergedXray.setAttribute("normal", new THREE.BufferAttribute(normArr, 3));
      mergedXray.setIndex(new THREE.BufferAttribute(idxArr, 1));
    }

    const capGeo = buildChamferedBlockGeometry(sx, sy, sz * 0.5, 0.12);
    capGeo.translate(0, 0, -sz * 0.25);
    const pedestalGeo = buildChamferedBlockGeometry(sx * 0.74, 0.12, sz * 0.38, 0.08);
    pedestalGeo.translate(0, sy * 0.5 + 0.055, -sz * 0.25);
    const blindingGeo = buildChamferedBlockGeometry(sx + 0.26, 0.06, sz + 0.26, 0.14);
    blindingGeo.translate(0, -sy * 0.5 - 0.03, 0);

    return {
      solidCapGeo: capGeo,
      solidPedestalGeo: pedestalGeo,
      blindingPadGeo: blindingGeo,
      walerBeams: walers,
      pitFloorGeo: floorGeo,
      pitWallGeo: wallGeo,
      pitRimGeo: rimGeo,
      xrayPilesGeo: mergedXray,
      solidPiles: sPiles,
      rebarBars: bars,
      dowelTips: tips,
      tinLinesGeo: tinGeo,
    };
  }, [sx, sy, sz, pileCountX, pileCountZ, pileDepth, pileRadius]);

  useEffect(
    () => () => {
      solidCapGeo.dispose();
      solidPedestalGeo.dispose();
      blindingPadGeo.dispose();
      pitFloorGeo.dispose();
      pitWallGeo.dispose();
      pitRimGeo.dispose();
      tinLinesGeo.dispose();
      xrayPilesGeo?.dispose();
    },
    [solidCapGeo, solidPedestalGeo, blindingPadGeo, pitFloorGeo, pitWallGeo, pitRimGeo, tinLinesGeo, xrayPilesGeo]
  );

  return (
    <group position={[cx, cy, cz]} rotation={[0, rotationY, 0]}>
      {/* Excavated cofferdam socket floor, shoring wall panels, steel waler ring & CAD rim */}
      <mesh geometry={pitFloorGeo} position={[0, -sy * 0.5 - pileDepth + 0.02, 0]} receiveShadow>
        <meshStandardMaterial color="#cfdce3" roughness={0.94} metalness={0.02} />
      </mesh>
      <mesh geometry={pitWallGeo} position={[0, -sy * 0.5 - pileDepth + 0.02, 0]}>
        <meshStandardMaterial color="#bcccd6" roughness={0.88} metalness={0.08} transparent opacity={0.55} side={THREE.DoubleSide} />
      </mesh>
      <group position={[0, -sy * 0.5 - pileDepth + 0.02, 0]}>
        <CadBoxes items={walerBeams} color={SCENE.steel} textureKind="steel" metalness={0.78} roughness={0.32} edgeOpacity={0.28} />
      </group>
      <lineSegments geometry={pitRimGeo} position={[0, -sy * 0.5 - pileDepth + 0.04, 0]}>
        <lineBasicMaterial color={SCENE.cadLine} transparent opacity={0.38} />
      </lineSegments>
      <lineSegments geometry={tinLinesGeo} position={[0, -sy * 0.5 - pileDepth + 0.03, 0]}>
        <lineBasicMaterial color={SCENE.tinMesh} transparent opacity={0.42} />
      </lineSegments>

      {/* Chamfered blinding pad + sculpted solid rear (-Z) pile cap & pedestal + smooth bored piles */}
      <CadSolid geometry={blindingPadGeo} color={SCENE.concreteDark} roughness={0.88} edgeOpacity={0.22} thresholdAngle={26} />
      <CadSolid geometry={solidCapGeo} color={SCENE.footing} roughness={0.84} edgeOpacity={0.24} thresholdAngle={24} />
      <CadSolid geometry={solidPedestalGeo} color={SCENE.concrete} roughness={0.82} edgeOpacity={0.24} thresholdAngle={24} />
      <TaperedMembers items={solidPiles} color={SCENE.concreteDark} roughness={0.82} radialSegments={18} />

      {/* X-Ray front (+Z) half of pile cap + X-Ray front bored piles + 3D rebar, dowels & helical cages */}
      <XRayBox center={[0, 0, sz * 0.25]} size={[sx, sy, sz * 0.5]} opacity={0.26} />
      {xrayPilesGeo && <XRayVolume geometry={xrayPilesGeo} opacity={0.22} wireOpacity={0.8} />}
      <TaperedMembers
        items={rebarBars}
        color={SCENE.xrayRebar}
        metalness={0.35}
        roughness={0.36}
        radialSegments={6}
        castShadow={false}
        receiveShadow={false}
      />
      {dowelTips.map((pt, idx) => (
        <mesh key={idx} position={pt}>
          <sphereGeometry args={[0.04, 8, 8]} />
          <meshBasicMaterial color={SCENE.datumOrange} />
        </mesh>
      ))}
    </group>
  );
}

/** Build a high-DPI borderless architectural CAD typography CanvasTexture (matching reference sheet lettering). */
function buildLabelTexture(text: string) {
  if (typeof document === "undefined") return null;
  const canvas = document.createElement("canvas");
  canvas.width = 512;
  canvas.height = 96;
  const ctx = canvas.getContext("2d");
  if (!ctx) return null;

  ctx.clearRect(0, 0, canvas.width, canvas.height);
  ctx.font = "700 38px 'Inter', 'JetBrains Mono', 'Segoe UI', sans-serif";
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";

  // Clean paper knockout halo around glyphs (no sticker box!) so CAD dimension lines never obscure letters
  ctx.lineJoin = "round";
  ctx.miterLimit = 2;
  ctx.strokeStyle = "rgba(255, 255, 255, 0.96)";
  ctx.lineWidth = 13;
  ctx.strokeText(text, canvas.width / 2, canvas.height / 2);

  ctx.fillStyle = "#162231";
  ctx.fillText(text, canvas.width / 2, canvas.height / 2);

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 8;
  tex.needsUpdate = true;
  return tex;
}

/** 3D Architectural Elevation Datum Callout (e.g., "EL +142.5m" sitting cleanly above a crisp orange horizontal datum line). */
export function CadElevationCallout({
  anchor,
  offset = [2.2, 0, 0],
  label,
  color = SCENE.datumOrange,
  scale = 1.02,
}: {
  anchor: Point;
  offset?: Point;
  label: string;
  color?: string;
  scale?: number;
}) {
  const end = useMemo<Point>(
    () => [anchor[0] + offset[0], anchor[1] + offset[1], anchor[2] + offset[2]],
    [anchor, offset]
  );
  const lineGeo = useMemo(() => {
    const pts = [
      anchor[0], anchor[1] - 0.1, anchor[2],
      anchor[0], anchor[1] + 0.1, anchor[2],
      anchor[0], anchor[1], anchor[2],
      end[0], anchor[1], end[2],
    ];
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(pts, 3));
    return g;
  }, [anchor, end]);

  const tex = useMemo(() => buildLabelTexture(label), [label]);

  useEffect(
    () => () => {
      lineGeo.dispose();
      tex?.dispose();
    },
    [lineGeo, tex]
  );

  return (
    <group>
      <lineSegments geometry={lineGeo} renderOrder={8}>
        <lineBasicMaterial color={color} transparent opacity={0.95} />
      </lineSegments>
      {tex && (
        <sprite
          position={[(anchor[0] + end[0]) * 0.5 + (offset[0] >= 0 ? 0.15 : -0.15), anchor[1] + 0.24, (anchor[2] + end[2]) * 0.5]}
          scale={[scale * 2.25, scale * 0.42, 1]}
          renderOrder={10}
        >
          <spriteMaterial map={tex} transparent depthTest={false} depthWrite={false} />
        </sprite>
      )}
    </group>
  );
}

/** 3D Architectural Span / Dimension Line with witness ticks, arrowheads, and crisp label (e.g., "SPAN 240m"). */
export function CadSpanDimension({
  start,
  end,
  label,
  witnessOffset = [0, 0, 0],
  color = SCENE.cadLine,
  scale = 1.06,
}: {
  start: Point;
  end: Point;
  label: string;
  witnessOffset?: Point;
  color?: string;
  scale?: number;
}) {
  const lineGeo = useMemo(() => {
    const a = new THREE.Vector3(...start);
    const b = new THREE.Vector3(...end);
    const w = new THREE.Vector3(...witnessOffset);
    const dir = b.clone().sub(a).normalize();
    const perp = new THREE.Vector3(-dir.z, 0, dir.x).normalize().multiplyScalar(0.28);
    const arrowLen = 0.34;
    const arrowWing = 0.14;

    const a1 = a.clone().add(dir.clone().multiplyScalar(arrowLen)).add(perp.clone().normalize().multiplyScalar(arrowWing));
    const a2 = a.clone().add(dir.clone().multiplyScalar(arrowLen)).add(perp.clone().normalize().multiplyScalar(-arrowWing));
    const b1 = b.clone().add(dir.clone().multiplyScalar(-arrowLen)).add(perp.clone().normalize().multiplyScalar(arrowWing));
    const b2 = b.clone().add(dir.clone().multiplyScalar(-arrowLen)).add(perp.clone().normalize().multiplyScalar(-arrowWing));

    const pts: number[] = [
      // Main dimension line
      a.x, a.y, a.z, b.x, b.y, b.z,
      // End tick marks
      a.x - perp.x, a.y, a.z - perp.z, a.x + perp.x, a.y, a.z + perp.z,
      b.x - perp.x, b.y, b.z - perp.z, b.x + perp.x, b.y, b.z + perp.z,
      // Arrowhead at A
      a.x, a.y, a.z, a1.x, a1.y, a1.z,
      a.x, a.y, a.z, a2.x, a2.y, a2.z,
      // Arrowhead at B
      b.x, b.y, b.z, b1.x, b1.y, b1.z,
      b.x, b.y, b.z, b2.x, b2.y, b2.z,
    ];

    if (w.lengthSq() > 0.001) {
      pts.push(
        a.x - w.x, a.y - w.y, a.z - w.z, a.x, a.y, a.z,
        b.x - w.x, b.y - w.y, b.z - w.z, b.x, b.y, b.z
      );
    }

    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(pts, 3));
    return g;
  }, [start, end, witnessOffset]);

  const tex = useMemo(() => buildLabelTexture(label), [label]);

  useEffect(
    () => () => {
      lineGeo.dispose();
      tex?.dispose();
    },
    [lineGeo, tex]
  );

  const mid: Point = [(start[0] + end[0]) * 0.5, (start[1] + end[1]) * 0.5 + 0.22, (start[2] + end[2]) * 0.5];

  return (
    <group>
      <lineSegments geometry={lineGeo} renderOrder={8}>
        <lineBasicMaterial color={color} transparent opacity={0.88} />
      </lineSegments>
      {tex && (
        <sprite position={mid} scale={[scale * 2.3, scale * 0.43, 1]} renderOrder={10}>
          <spriteMaterial map={tex} transparent depthTest={false} depthWrite={false} />
        </sprite>
      )}
    </group>
  );
}

/** Glowing orange civil survey control stations + dashed traverse polyline across the real terrain. */
export function SurveyControlPins({
  stations,
  heightFn,
}: {
  stations: [number, number][];
  heightFn: (x: number, z: number) => number;
}) {
  const traverseGeo = useMemo(() => {
    const pts: number[] = [];
    for (let i = 0; i < stations.length - 1; i++) {
      const [x1, z1] = stations[i];
      const [x2, z2] = stations[i + 1];
      const segs = 24;
      for (let s = 0; s < segs; s += 2) {
        const t0 = s / segs;
        const t1 = (s + 1.15) / segs;
        const ax = THREE.MathUtils.lerp(x1, x2, t0);
        const az = THREE.MathUtils.lerp(z1, z2, t0);
        const bx = THREE.MathUtils.lerp(x1, x2, Math.min(1, t1));
        const bz = THREE.MathUtils.lerp(z1, z2, Math.min(1, t1));
        pts.push(ax, heightFn(ax, az) + 0.04, az, bx, heightFn(bx, bz) + 0.04, bz);
      }
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(pts, 3));
    return g;
  }, [stations, heightFn]);

  useEffect(() => () => traverseGeo.dispose(), [traverseGeo]);

  return (
    <group>
      <lineSegments geometry={traverseGeo}>
        <lineBasicMaterial color={SCENE.datumOrange} transparent opacity={0.72} />
      </lineSegments>
      {stations.map(([x, z], idx) => {
        const y = heightFn(x, z);
        return (
          <group key={idx} position={[x, y, z]}>
            <mesh position={[0, 0.14, 0]}>
              <cylinderGeometry args={[0.012, 0.012, 0.28, 6]} />
              <meshBasicMaterial color={SCENE.datumOrange} />
            </mesh>
            <mesh position={[0, 0.29, 0]}>
              <sphereGeometry args={[0.055, 12, 12]} />
              <meshBasicMaterial color={SCENE.datumOrange} />
            </mesh>
            <mesh position={[0, 0.025, 0]} rotation={[-Math.PI / 2, 0, 0]}>
              <ringGeometry args={[0.11, 0.145, 20]} />
              <meshBasicMaterial color={SCENE.datumOrange} transparent opacity={0.75} side={THREE.DoubleSide} />
            </mesh>
          </group>
        );
      })}
    </group>
  );
}
