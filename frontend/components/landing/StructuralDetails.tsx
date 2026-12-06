"use client";

import { useLayoutEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { SCENE } from "./scene-theme";
import { getMaterialTextures, type PbrTextureKind } from "./scene-textures";
import { alignmentZ, bridgeGrade, roadGrade, roadZ, terrainHeight } from "./engineeringSite";

type Point = [number, number, number];
type Member = { center: Point; size: Point; rotation?: Point };

function beam(a: Point, b: Point, width: number, depth = width): Member {
  const start = new THREE.Vector3(...a);
  const end = new THREE.Vector3(...b);
  const direction = end.clone().sub(start);
  const rotation = new THREE.Euler().setFromQuaternion(
    new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), direction.clone().normalize())
  );
  return {
    center: start.add(end).multiplyScalar(0.5).toArray() as Point,
    size: [width, direction.length(), depth],
    rotation: [rotation.x, rotation.y, rotation.z],
  };
}

/** Curved arch-gravity dam centerline offset (convex upstream into the reservoir). */
export function damCurveZ(x: number) {
  const nx = Math.max(-1, Math.min(1, x / 8));
  return 1.35 * (1 - nx * nx);
}

/** Hook for cached PBR material props so concrete/steel/hardware share consistent shading. */
function usePbrProps(kind: PbrTextureKind, color: string, metalness: number, roughness: number) {
  const pbr = useMemo(() => getMaterialTextures(kind), [kind]);
  const ns = metalness > 0 ? 0.45 : 1.15;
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

/** Instanced cylindrical/tapered beams (cables, tapered pylon legs, masts) in 1 draw call. */
function TaperedMembers({
  items,
  color,
  metalness = 0,
  roughness = 0.85,
  textureKind = "concrete",
  topScale = 1,
  radialSegments = 10,
}: {
  items: Member[];
  color: string;
  metalness?: number;
  roughness?: number;
  textureKind?: PbrTextureKind;
  topScale?: number;
  radialSegments?: number;
}) {
  const ref = useRef<THREE.InstancedMesh>(null);
  const matProps = usePbrProps(textureKind, color, metalness, roughness);

  useLayoutEffect(() => {
    const transform = new THREE.Object3D();
    items.forEach((item, i) => {
      transform.position.set(...item.center);
      transform.scale.set(...item.size);
      transform.rotation.set(...(item.rotation ?? [0, 0, 0]));
      transform.updateMatrix();
      ref.current?.setMatrixAt(i, transform.matrix);
    });
    if (ref.current) {
      ref.current.instanceMatrix.needsUpdate = true;
      ref.current.computeBoundingSphere();
    }
  }, [items]);

  return (
    <instancedMesh ref={ref} args={[undefined, undefined, items.length]} castShadow receiveShadow>
      <cylinderGeometry args={[0.5 * topScale, 0.5, 1, radialSegments]} />
      <meshStandardMaterial {...matProps} />
    </instancedMesh>
  );
}

function BoxMembers({
  items,
  color,
  metalness = 0,
  roughness = 0.86,
  textureKind = "concrete",
}: {
  items: Member[];
  color: string;
  metalness?: number;
  roughness?: number;
  textureKind?: PbrTextureKind;
}) {
  const ref = useRef<THREE.InstancedMesh>(null);
  const matProps = usePbrProps(textureKind, color, metalness, roughness);

  useLayoutEffect(() => {
    const transform = new THREE.Object3D();
    items.forEach((item, i) => {
      transform.position.set(...item.center);
      transform.scale.set(...item.size);
      transform.rotation.set(...(item.rotation ?? [0, 0, 0]));
      transform.updateMatrix();
      ref.current?.setMatrixAt(i, transform.matrix);
    });
    if (ref.current) {
      ref.current.instanceMatrix.needsUpdate = true;
      ref.current.computeBoundingSphere();
    }
  }, [items]);

  return (
    <instancedMesh ref={ref} args={[undefined, undefined, items.length]} castShadow receiveShadow>
      <boxGeometry />
      <meshStandardMaterial {...matProps} />
    </instancedMesh>
  );
}

/** Aerodynamic trapezoidal box-girder extruded cleanly along the bridge alignment. */
function buildBoxGirderGeometry() {
  const segs = 48;
  // Cross-section in (localZ, localY) relative to bridgeGrade(x)
  const profile: [number, number][] = [
    [-0.54, -0.02],
    [0.54, -0.02],
    [0.48, -0.09],
    [0.29, -0.26],
    [-0.29, -0.26],
    [-0.48, -0.09],
    [-0.54, -0.02],
  ];
  const positions: number[] = [];
  const uvs: number[] = [];
  const indices: number[] = [];

  for (let i = 0; i <= segs; i++) {
    const u = i / segs;
    const x = -10.1 + u * 20.2;
    const y0 = bridgeGrade(x);
    const z0 = alignmentZ(x);
    for (let j = 0; j < profile.length; j++) {
      const [dz, dy] = profile[j];
      positions.push(x, y0 + dy, z0 + dz);
      uvs.push(u * 8, j / (profile.length - 1));
    }
  }
  const stride = profile.length;
  for (let i = 0; i < segs; i++) {
    for (let j = 0; j < stride - 1; j++) {
      const a = i * stride + j;
      const b = (i + 1) * stride + j;
      const c = (i + 1) * stride + (j + 1);
      const d = i * stride + (j + 1);
      indices.push(a, b, d, b, c, d);
    }
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  geo.setAttribute("uv", new THREE.Float32BufferAttribute(uvs, 2));
  geo.setIndex(indices);
  geo.computeVertexNormals();
  return geo;
}

/** Smooth continuous concrete ogee spillway chute (concave-convex curve, zero stacked blocks). */
function buildOgeeSpillwayGeometry() {
  const profile = new THREE.Shape();
  profile.moveTo(0.2, 0.08);
  profile.lineTo(0.2, 2.12);
  // Smooth ogee crest & plunging concave chute protruding cleanly down the -Z downstream face
  const steps = 24;
  for (let i = 0; i <= steps; i++) {
    const t = i / steps;
    const xOut = 0.2 + t * 2.35;
    const yOut = 2.12 * Math.pow(1 - t, 1.35) + 0.14 * Math.sin(t * Math.PI);
    profile.lineTo(xOut, Math.max(0.08, yOut));
  }
  profile.lineTo(2.6, 0.08);
  profile.closePath();

  const geo = new THREE.ExtrudeGeometry(profile, {
    depth: 3.4,
    bevelEnabled: true,
    bevelThickness: 0.025,
    bevelSize: 0.02,
    bevelSegments: 2,
    curveSegments: 16,
  });
  geo.rotateY(Math.PI / 2);
  geo.translate(-1.7, 0, damCurveZ(0));
  geo.computeVertexNormals();
  return geo;
}

/** Slim rounded-cutwater spillway pier (stadium profile extruded vertically with bevels). */
function buildCutwaterPierGeometry() {
  const s = new THREE.Shape();
  const r = 0.11;
  s.absarc(0, 1.35, r, 0, Math.PI, false);
  s.lineTo(-r, -0.15);
  s.absarc(0, -0.15, r, Math.PI, Math.PI * 2, false);
  s.closePath();
  const geo = new THREE.ExtrudeGeometry(s, {
    depth: 2.35,
    bevelEnabled: true,
    bevelThickness: 0.025,
    bevelSize: 0.02,
    bevelSegments: 2,
  });
  geo.rotateX(-Math.PI / 2);
  geo.computeVertexNormals();
  return geo;
}

/** Sculpted concrete arch bridge ring for the highway river crossing. */
function buildRoadArchGeometry() {
  const s = new THREE.Shape();
  const halfSpan = 2.25;
  s.moveTo(-halfSpan, -0.85);
  s.lineTo(-halfSpan, -0.015);
  s.lineTo(halfSpan, -0.015);
  s.lineTo(halfSpan, -0.85);
  s.lineTo(halfSpan - 0.35, -0.85);
  // Smooth parabolic arch soffit underneath so the river flows cleanly through
  for (let i = 16; i >= 0; i--) {
    const t = -1 + (2 * i) / 16;
    const x = t * (halfSpan - 0.35);
    const y = -0.85 + 0.68 * (1 - t * t);
    s.lineTo(x, y);
  }
  s.closePath();
  const geo = new THREE.ExtrudeGeometry(s, {
    depth: 1.06,
    bevelEnabled: true,
    bevelThickness: 0.02,
    bevelSize: 0.02,
    bevelSegments: 2,
  });
  geo.translate(0, 0, -0.53);
  geo.computeVertexNormals();
  return geo;
}

/** Tapered concrete pipe saddle with concave cradle. */
function buildPipeSaddleGeometry() {
  const s = new THREE.Shape();
  s.moveTo(-0.18, -0.22);
  s.lineTo(0.18, -0.22);
  s.lineTo(0.12, 0.05);
  s.absarc(0, 0.14, 0.105, -0.25, Math.PI + 0.25, true);
  s.lineTo(-0.12, 0.05);
  s.closePath();
  const geo = new THREE.ExtrudeGeometry(s, {
    depth: 0.22,
    bevelEnabled: true,
    bevelThickness: 0.015,
    bevelSize: 0.015,
    bevelSegments: 2,
  });
  geo.rotateY(Math.PI / 2);
  geo.translate(-0.11, 0, 0);
  geo.computeVertexNormals();
  return geo;
}

export function BridgeStructure() {
  const concreteMat = usePbrProps("concrete", SCENE.concrete, 0.04, 0.86);
  const steelMat = usePbrProps("steel", SCENE.steel, 0.78, 0.34);

  const boxGirderGeo = useMemo(() => buildBoxGirderGeometry(), []);

  const { pylonLegs, pierColumns, pileCaps, concreteBlocks, steelBlocks, cables, rails, laneMarks } = useMemo(() => {
    const legList: Member[] = [];
    const pierList: Member[] = [];
    const capList: Member[] = [];
    const cBlocks: Member[] = [];
    const sBlocks: Member[] = [];
    const cableList: Member[] = [];
    const railList: Member[] = [];
    const marks: Member[] = [];

    // 1. Twin Sculpted Tapered Concrete A-Frame Pylons at x = -4.2 and x = +4.2
    for (const px of [-4.2, 4.2]) {
      const pz = alignmentZ(px);
      const baseY = terrainHeight(px, pz) - 0.16;
      const deckY = bridgeGrade(px);
      const topY = deckY + 3.15;

      // Beveled octagonal pile cap + elliptical river cutwater pedestal
      capList.push({ center: [px, baseY + 0.12, pz], size: [1.35, 0.34, 1.95] });
      pierList.push({ center: [px, baseY + 0.42, pz], size: [0.68, 0.44, 1.55] });

      // Tapered octagonal concrete legs angling gracefully inward toward apex
      for (const side of [-1, 1]) {
        legList.push(beam([px, baseY + 0.45, pz + side * 0.72], [px, topY, pz + side * 0.22], 0.28, 0.32));
        cBlocks.push({ center: [px, topY + 0.06, pz + side * 0.22], size: [0.24, 0.12, 0.24] });
      }

      // Sculpted crossbeams & apex saddle
      cBlocks.push(
        { center: [px, deckY - 0.44, pz], size: [0.36, 0.2, 1.32] },
        { center: [px, deckY + 1.85, pz], size: [0.2, 0.18, 0.82] },
        { center: [px, topY - 0.08, pz], size: [0.24, 0.22, 0.68] }
      );
      sBlocks.push({ center: [px, topY + 0.12, pz], size: [0.22, 0.12, 0.44] });

      // Semi-harp dark-steel stay cables
      const cableOffsets = [0.85, 1.55, 2.25, 2.95, 3.65, 4.35, 5.0];
      cableOffsets.forEach((off, idx) => {
        const anchorY = deckY + 1.95 + idx * 0.175;
        const t = (anchorY - (baseY + 0.45)) / (topY - (baseY + 0.45));
        const legZOffset = THREE.MathUtils.lerp(0.72, 0.22, t);
        for (const dir of [-1, 1]) {
          const dx = px + dir * off;
          if (Math.abs(dx) > 9.65) continue;
          const dz = alignmentZ(dx);
          const dy = bridgeGrade(dx) + 0.05;
          for (const side of [-1, 1]) {
            const legZ = pz + side * legZOffset;
            cableList.push(beam([px, anchorY, legZ], [dx, dy, dz + side * 0.49], 0.015));
            sBlocks.push({ center: [px, anchorY, legZ], size: [0.075, 0.07, 0.075] });
            sBlocks.push({ center: [dx, dy + 0.025, dz + side * 0.49], size: [0.06, 0.05, 0.06] });
          }
        }
      });
    }

    // 2. Rounded Cutwater Approach Piers & Sloped Concrete Abutments
    for (const px of [-7.6, 7.6]) {
      const pz = alignmentZ(px);
      const baseY = terrainHeight(px, pz) - 0.18;
      const deckY = bridgeGrade(px);
      capList.push({ center: [px, baseY + 0.08, pz], size: [0.92, 0.26, 1.38] });
      for (const s of [-0.28, 0.28]) {
        pierList.push({
          center: [px, (baseY + deckY - 0.36) / 2, pz + s],
          size: [0.24, Math.max(0.25, deckY - 0.36 - baseY), 0.34],
        });
      }
      cBlocks.push({ center: [px, deckY - 0.36, pz], size: [0.34, 0.18, 1.06] });
    }

    for (const ax of [-10.1, 10.1]) {
      const az = alignmentZ(ax);
      const ay = bridgeGrade(ax);
      const ty = terrainHeight(ax, az);
      cBlocks.push(
        { center: [ax, (ay + ty) / 2 - 0.08, az], size: [0.68, Math.max(0.6, ay - ty + 0.4), 1.3] },
        { center: [ax + (ax < 0 ? -0.35 : 0.35), ay - 0.24, az], size: [0.55, 0.44, 1.42] }
      );
      sBlocks.push({ center: [ax, ay + 0.02, az], size: [0.08, 0.025, 1.02] });
    }

    // 3. New Jersey Concrete Barriers, Cylindrical Steel Railings, Light Masts & Lane Markings (extending onto left/right approaches)
    for (let x = -20.5; x < 20.5; x += 0.5) {
      const z = alignmentZ(x);
      const y = bridgeGrade(x);
      const nextY = bridgeGrade(x + 0.5);
      const nextZ = alignmentZ(x + 0.5);
      const yaw = -Math.atan(0.005 * x);

      for (const side of [-1, 1]) {
        cBlocks.push({
          center: [x + 0.25, y + 0.055, z + side * 0.48],
          size: [0.51, 0.1, 0.065],
          rotation: [0, yaw, Math.atan(0.02)],
        });
        if (Math.abs(x) <= 10.2) {
          railList.push({ center: [x, y + 0.18, z + side * 0.53], size: [0.02, 0.22, 0.02] });
          railList.push(beam([x, y + 0.28, z + side * 0.53], [x + 0.5, nextY + 0.28, nextZ + side * 0.53], 0.02));
        }
      }

      if (Math.round((x + 22) * 2) % 2 === 0) {
        marks.push({ center: [x + 0.22, y + 0.014, z], size: [0.28, 0.01, 0.028], rotation: [0, yaw, Math.atan(0.02)] });
      }
    }

    for (const x of [-15.5, -11.5, -8.2, -1.6, 1.6, 8.2, 11.5, 15.5]) {
      const z = alignmentZ(x) + 0.53;
      const y = bridgeGrade(x);
      railList.push(
        { center: [x, y + 0.58, z], size: [0.028, 1.16, 0.028] },
        beam([x, y + 1.12, z], [x, y + 1.18, z - 0.3], 0.02)
      );
      sBlocks.push({ center: [x, y + 1.17, z - 0.32], size: [0.14, 0.036, 0.07] });
    }

    return {
      pylonLegs: legList,
      pierColumns: pierList,
      pileCaps: capList,
      concreteBlocks: cBlocks,
      steelBlocks: sBlocks,
      cables: cableList,
      rails: railList,
      laneMarks: marks,
    };
  }, []);

  return (
    <group>
      <mesh geometry={boxGirderGeo} castShadow receiveShadow>
        <meshStandardMaterial {...steelMat} />
      </mesh>
      <TaperedMembers items={pylonLegs} color={SCENE.concrete} metalness={0.04} roughness={0.86} textureKind="concrete" topScale={0.62} radialSegments={8} />
      <TaperedMembers items={pierColumns} color={SCENE.concrete} metalness={0.04} roughness={0.86} textureKind="concrete" topScale={0.85} radialSegments={16} />
      <TaperedMembers items={pileCaps} color={SCENE.footing} metalness={0.04} roughness={0.9} textureKind="concrete" topScale={0.84} radialSegments={8} />
      <BoxMembers items={concreteBlocks} color={SCENE.concrete} metalness={0.04} roughness={0.86} textureKind="concrete" />
      <BoxMembers items={steelBlocks} color={SCENE.steel} metalness={0.78} roughness={0.34} textureKind="steel" />
      <TaperedMembers items={cables} color="#475569" metalness={0.86} roughness={0.28} textureKind="steel" radialSegments={6} />
      <TaperedMembers items={rails} color={SCENE.hardware} metalness={0.8} roughness={0.32} textureKind="hardware" radialSegments={8} />
      <BoxMembers items={laneMarks} color="#d6d3cd" roughness={0.74} />
      <mesh position={[0, 0, 0]} visible={false}>
        <boxGeometry />
        <meshStandardMaterial {...concreteMat} />
      </mesh>
    </group>
  );
}

export function RoadStructure() {
  const concreteMat = usePbrProps("concrete", SCENE.concrete, 0.04, 0.86);
  const archGeo = useMemo(() => buildRoadArchGeometry(), []);
  const riverMidX = Math.sin(roadZ(0) * 0.24) * 1.5;

  const details = useMemo(() => {
    const rails: Member[] = [];
    const drains: Member[] = [];
    const markers: Member[] = [];
    const lights: Member[] = [];
    const concrete: Member[] = [];

    for (let x = -16; x < 16; x += 0.65) {
      const y = roadGrade(x);
      const zCenter = roadZ(x);
      const riverCenter = Math.sin(zCenter * 0.24) * 1.5;
      const overRiver = Math.abs(x - riverCenter) < 2.25;

      for (const side of [-1, 1]) {
        const z = zCenter + side * 0.48;
        const fill = y - terrainHeight(x, z);
        if (fill > 0.25 || overRiver) {
          rails.push({ center: [x, y + 0.08, z], size: [0.022, 0.2, 0.022] });
          rails.push(beam([x, y + 0.16, z], [x + 0.65, roadGrade(x + 0.65) + 0.16, roadZ(x + 0.65) + side * 0.48], 0.036));
        } else {
          drains.push({ center: [x, y - 0.018, z], size: [0.6, 0.03, 0.06], rotation: [0, -Math.atan(0.005 * x), 0] });
        }
      }
      if (Math.round((x + 16) / 0.65) % 2 === 0) {
        markers.push({ center: [x + 0.2, y + 0.055, zCenter], size: [0.3, 0.01, 0.028], rotation: [0, -Math.atan(0.005 * x), 0] });
      }
    }

    // Sloped concrete wing-walls anchored into riverbanks
    for (const ax of [riverMidX - 2.3, riverMidX + 2.3]) {
      const az = roadZ(ax);
      const ay = roadGrade(ax);
      const ty = terrainHeight(ax, az);
      concrete.push({ center: [ax, (ay + ty) / 2 - 0.06, az], size: [0.46, Math.max(0.55, ay - ty + 0.35), 1.24] });
    }

    for (let x = -15; x <= 15; x += 5) {
      const z = roadZ(x) + 0.55;
      const y = roadGrade(x);
      lights.push(
        { center: [x, y + 0.6, z], size: [0.026, 1.2, 0.026] },
        beam([x, y + 1.15, z], [x, y + 1.15, z - 0.32], 0.018)
      );
      drains.push({ center: [x, y + 1.15, z - 0.35], size: [0.13, 0.04, 0.07] });
    }
    return { rails, drains, markers, lights, concrete };
  }, [riverMidX]);

  return (
    <group>
      <mesh
        geometry={archGeo}
        position={[riverMidX, roadGrade(riverMidX), roadZ(riverMidX)]}
        rotation={[0, -Math.atan(0.005 * riverMidX), 0]}
        castShadow
        receiveShadow
      >
        <meshStandardMaterial {...concreteMat} />
      </mesh>
      <TaperedMembers items={details.rails} color={SCENE.hardware} metalness={0.8} roughness={0.34} textureKind="hardware" radialSegments={8} />
      <BoxMembers items={details.drains} color={SCENE.footing} metalness={0.04} roughness={0.9} textureKind="concrete" />
      <BoxMembers items={details.concrete} color={SCENE.concrete} metalness={0.04} roughness={0.86} textureKind="concrete" />
      <BoxMembers items={details.markers} color="#d6d3cd" roughness={0.75} />
      <TaperedMembers items={details.lights} color={SCENE.steel} metalness={0.78} roughness={0.36} textureKind="steel" radialSegments={8} />
    </group>
  );
}

export function PipelineStructure() {
  const concreteMat = usePbrProps("concrete", SCENE.concrete, 0.04, 0.86);
  const steelTex = useMemo(() => getMaterialTextures("steel"), []);
  const saddleGeo = useMemo(() => buildPipeSaddleGeometry(), []);

  const { saddlePositions, anchorBlocks, truss, valveCopper } = useMemo(() => {
    const saddles: Point[] = [];
    const anchors: Member[] = [];
    const trussItems: Member[] = [];
    const copperItems: Member[] = [];

    for (let x = -16; x <= 16; x += 1) {
      const z = alignmentZ(x);
      const y = terrainHeight(x, z);
      const riverX = Math.sin(z * 0.24) * 1.5;
      if (Math.abs(x - riverX) < 1.8) continue;
      saddles.push([x, y + 0.02, z]);
    }
    for (const ax of [-16.3, 16.3]) {
      const az = alignmentZ(ax);
      anchors.push({ center: [ax, terrainHeight(ax, az) + 0.02, az], size: [0.58, 0.44, 0.8] });
    }

    for (const px of [-2.2, 2.2]) {
      const pz = alignmentZ(px);
      const ty = terrainHeight(px, pz);
      saddles.push([px, ty + 0.02, pz]);
      trussItems.push({ center: [px, ty + 0.26, pz], size: [0.1, 0.42, 0.36] });
    }
    for (let x = -2.2; x < 2.2; x += 0.55) {
      const z1 = alignmentZ(x);
      const z2 = alignmentZ(x + 0.55);
      const y1 = terrainHeight(x, z1) + 0.18;
      const y2 = terrainHeight(x + 0.55, z2) + 0.18;
      for (const s of [-0.15, 0.15]) {
        trussItems.push(beam([x, y1 - 0.12, z1 + s], [x + 0.55, y2 - 0.12, z2 + s], 0.02));
        trussItems.push(beam([x, y1 + 0.22, z1 + s], [x + 0.55, y2 + 0.22, z2 + s], 0.02));
        trussItems.push(beam([x, y1 - 0.12, z1 + s], [x + 0.55, y2 + 0.22, z2 + s], 0.015));
      }
    }

    const vz = alignmentZ(-5);
    const vy = terrainHeight(-5, vz) + 0.16;
    trussItems.push({ center: [-5, vy + 0.14, vz], size: [0.22, 0.22, 0.22] });
    copperItems.push(
      { center: [-5, vy + 0.32, vz], size: [0.045, 0.18, 0.045] },
      { center: [-5, vy + 0.42, vz], size: [0.2, 0.025, 0.2] }
    );

    return { saddlePositions: saddles, anchorBlocks: anchors, truss: trussItems, valveCopper: copperItems };
  }, []);

  return (
    <group>
      {saddlePositions.map((pos, i) => (
        <mesh
          key={i}
          geometry={saddleGeo}
          position={pos}
          rotation={[0, -Math.atan(0.005 * pos[0]), 0]}
          castShadow
          receiveShadow
        >
          <meshStandardMaterial {...concreteMat} />
        </mesh>
      ))}
      <BoxMembers items={anchorBlocks} color={SCENE.concrete} metalness={0.04} roughness={0.88} textureKind="concrete" />
      <TaperedMembers items={truss} color={SCENE.steel} metalness={0.82} roughness={0.34} textureKind="steel" radialSegments={8} />
      <TaperedMembers items={valveCopper} color={SCENE.copperAccent} metalness={0.86} roughness={0.26} textureKind="hardware" radialSegments={12} />
      {Array.from({ length: 33 }, (_, i) => i - 16).map((x) => {
        const z = alignmentZ(x);
        const y = terrainHeight(x, z) + 0.16;
        const tangent = new THREE.Vector3(
          0.02,
          terrainHeight(x + 0.01, alignmentZ(x + 0.01)) - terrainHeight(x - 0.01, alignmentZ(x - 0.01)),
          alignmentZ(x + 0.01) - alignmentZ(x - 0.01)
        ).normalize();
        const quaternion = new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 0, 1), tangent);
        return (
          <group key={x} position={[x, y, z]} quaternion={quaternion}>
            <mesh castShadow>
              <torusGeometry args={[0.072, 0.015, 8, 16]} />
              <meshStandardMaterial
                color={SCENE.steel}
                metalness={0.84}
                roughness={0.32}
                map={steelTex?.map ?? null}
                normalMap={steelTex?.normalMap ?? null}
                roughnessMap={steelTex?.roughnessMap ?? null}
              />
            </mesh>
          </group>
        );
      })}
    </group>
  );
}

export function DamStructure() {
  const concreteMat = usePbrProps("concrete", SCENE.concrete, 0.04, 0.86);
  const steelMat = usePbrProps("steel", SCENE.steel, 0.8, 0.34);

  const ogeeGeo = useMemo(() => buildOgeeSpillwayGeometry(), []);
  const pierGeo = useMemo(() => buildCutwaterPierGeometry(), []);

  const { crestConcrete, steelRails, gateArms } = useMemo(() => {
    const cList: Member[] = [];
    const rList: Member[] = [];
    const arms: Member[] = [];

    // Smooth curved crest roadway & delicate dark gunmetal handrails
    for (let x = -7.8; x < 7.8; x += 0.65) {
      const z1 = damCurveZ(x);
      const z2 = damCurveZ(x + 0.65);
      const mx = x + 0.325;
      const mz = (z1 + z2) / 2;
      const yaw = Math.atan2(z2 - z1, 0.65);
      cList.push({ center: [mx, 2.42, mz], size: [0.68, 0.1, 0.5], rotation: [0, -yaw, 0] });
      for (const side of [-0.21, 0.21]) {
        rList.push(beam([x, 2.54, z1 + side], [x + 0.65, 2.54, z2 + side], 0.02));
        rList.push({ center: [x, 2.49, z1 + side], size: [0.02, 0.16, 0.02] });
      }
    }

    // Recessed concrete stilling basin apron at downstream toe
    const toeZ = damCurveZ(0) - 2.38;
    cList.push(
      { center: [0, 0.06, toeZ], size: [4.0, 0.14, 1.05] },
      { center: [0, 0.15, toeZ - 0.48], size: [4.0, 0.2, 0.18] }
    );

    // Radial Tainter gate hoist arms
    for (const bx of [-1.28, -0.42, 0.42, 1.28]) {
      const bz = damCurveZ(bx);
      arms.push(
        { center: [bx, 2.55, bz - 0.16], size: [0.032, 0.36, 0.032] },
        { center: [bx, 2.74, bz - 0.16], size: [0.64, 0.05, 0.1] }
      );
    }

    return { crestConcrete: cList, steelRails: rList, gateArms: arms };
  }, []);

  return (
    <group>
      {/* Smooth curved concrete ogee spillway chute (zero stacked steps) */}
      <mesh geometry={ogeeGeo} castShadow receiveShadow>
        <meshStandardMaterial {...concreteMat} />
      </mesh>

      {/* Slim rounded-cutwater spillway piers */}
      {[-1.72, -0.86, 0, 0.86, 1.72].map((px) => (
        <mesh
          key={px}
          geometry={pierGeo}
          position={[px, 0.08, damCurveZ(px)]}
          castShadow
          receiveShadow
        >
          <meshStandardMaterial {...concreteMat} />
        </mesh>
      ))}

      {/* Curved dark gunmetal radial Tainter gates recessed inside the 4 bays */}
      {[-1.29, -0.43, 0.43, 1.29].map((bx) => (
        <mesh
          key={bx}
          position={[bx, 2.1, damCurveZ(bx) - 0.04]}
          rotation={[0, 0, Math.PI / 2]}
          castShadow
        >
          <cylinderGeometry args={[0.42, 0.42, 0.66, 16, 1, false, -0.45, 0.95]} />
          <meshStandardMaterial {...steelMat} />
        </mesh>
      ))}

      <BoxMembers items={crestConcrete} color={SCENE.concrete} metalness={0.04} roughness={0.86} textureKind="concrete" />
      <TaperedMembers items={steelRails} color={SCENE.steel} metalness={0.8} roughness={0.34} textureKind="steel" radialSegments={8} />
      <BoxMembers items={gateArms} color={SCENE.steel} metalness={0.8} roughness={0.34} textureKind="steel" />
    </group>
  );
}
