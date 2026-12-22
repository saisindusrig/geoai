"use client";

import { useEffect, useMemo } from "react";
import * as THREE from "three";
import { SCENE } from "./scene-theme";
import { alignmentZ, bridgeGrade, roadGrade, roadZ, terrainHeight } from "./engineeringSite";
import {
  beam,
  BoredPileFoundation,
  buildRebarCageMembers,
  CadBoxes,
  CadElevationCallout,
  CadSolid,
  CadSpanDimension,
  TaperedMembers,
  XRayBox,
  XRayVolume,
  type Member,
  type Point,
} from "./bimPrimitives";
import {
  buildArchedPortalBeamGeometry,
  buildChamferedBlockGeometry,
  buildChamferedPylonLegGeometry,
  buildCurvedPipeSaddleGeometry,
  buildCurvedPowerhouseGeometry,
  buildCutwaterPedestalGeometry,
  buildHammerheadPierCapGeometry,
  buildSculptedAbutmentGeometry,
  buildSlopedWingwallGeometry,
  buildSweptClosedProfileGeometry,
  deckWindFairingProfile,
  newJerseyBarrierProfile,
} from "./sculptedGeometries";

/** Curved arch-gravity dam centerline offset (convex upstream into the reservoir). */
export function damCurveZ(x: number) {
  const nx = Math.max(-1, Math.min(1, x / 8.5));
  return 1.45 * (1 - nx * nx);
}

/** Extrude a 2D cross-section profile along an X range [xStart, xEnd] following yFn(x) and zFn(x). */
function buildSweptProfileGeometry(
  rawProfile: [number, number][],
  xStart: number,
  xEnd: number,
  segs: number,
  yFn: (x: number) => number,
  zFn: (x: number) => number
) {
  const open = rawProfile.slice(0, -1);
  let area = 0;
  for (let i = 0; i < open.length; i++) {
    const [z0, y0] = open[i];
    const [z1, y1] = open[(i + 1) % open.length];
    area += z0 * y1 - z1 * y0;
  }
  // Positive signed area (CCW in (dz, dy)) guarantees outward normals for (a, b, d, b, c, d).
  const profile = area < 0 ? [...rawProfile].reverse() : rawProfile;

  const positions: number[] = [];
  const uvs: number[] = [];
  const indices: number[] = [];

  for (let i = 0; i <= segs; i++) {
    const u = i / segs;
    const x = xStart + u * (xEnd - xStart);
    const y0 = yFn(x);
    const z0 = zFn(x);
    for (let j = 0; j < profile.length; j++) {
      const [dz, dy] = profile[j];
      positions.push(x, y0 + dy, z0 + dz);
      uvs.push(u * 6, j / Math.max(1, profile.length - 1));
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

  // End caps so cutaway cross-sections are solid outward-facing architectural faces
  const addCap = (ringIdx: number, flip: boolean) => {
    const shape = new THREE.Shape();
    shape.moveTo(profile[0][0], profile[0][1]);
    for (let j = 1; j < profile.length - 1; j++) shape.lineTo(profile[j][0], profile[j][1]);
    shape.closePath();
    const capGeo = new THREE.ShapeGeometry(shape);
    const cPos = capGeo.attributes.position;
    const cIdx = capGeo.index;
    const x = ringIdx === 0 ? xStart : xEnd;
    const y0 = yFn(x);
    const z0 = zFn(x);
    const baseVertex = positions.length / 3;
    for (let k = 0; k < cPos.count; k++) {
      positions.push(x, y0 + cPos.getY(k), z0 + cPos.getX(k));
      uvs.push(0.5, 0.5);
    }
    if (cIdx) {
      for (let k = 0; k < cIdx.count; k += 3) {
        const i0 = baseVertex + cIdx.getX(k);
        const i1 = baseVertex + cIdx.getX(k + 1);
        const i2 = baseVertex + cIdx.getX(k + 2);
        if (flip) indices.push(i0, i2, i1);
        else indices.push(i0, i1, i2);
      }
    }
    capGeo.dispose();
  };
  addCap(0, false);
  addCap(segs, true);

  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  geo.setAttribute("uv", new THREE.Float32BufferAttribute(uvs, 2));
  geo.setIndex(indices);
  geo.computeVertexNormals();
  return geo;
}

const BRIDGE_GIRDER_PROFILE: [number, number][] = [
  [-0.68, 0.0],
  [0.68, 0.0],
  [0.64, -0.07],
  [0.44, -0.11],
  [0.34, -0.34],
  [-0.34, -0.34],
  [-0.44, -0.11],
  [-0.64, -0.07],
  [-0.68, 0.0],
];

/** Twin-cell hollow concrete diaphragm frame inside the bridge box-girder cutaway. */
function buildHollowDiaphragmGeometry() {
  const outer = new THREE.Shape();
  outer.moveTo(-0.66, 0.0);
  outer.lineTo(0.66, 0.0);
  outer.lineTo(0.62, -0.07);
  outer.lineTo(0.43, -0.11);
  outer.lineTo(0.33, -0.34);
  outer.lineTo(-0.33, -0.34);
  outer.lineTo(-0.43, -0.11);
  outer.lineTo(-0.62, -0.07);
  outer.closePath();

  // Left & right hollow trapezoidal box cells
  for (const s of [-1, 1]) {
    const hole = new THREE.Path();
    const zInner = s * 0.045;
    const zOuter = s * 0.31;
    const zBot = s * 0.25;
    if (s > 0) {
      hole.moveTo(zInner, -0.06);
      hole.lineTo(zOuter, -0.08);
      hole.lineTo(zBot, -0.27);
      hole.lineTo(zInner, -0.27);
    } else {
      hole.moveTo(zInner, -0.06);
      hole.lineTo(zInner, -0.27);
      hole.lineTo(zBot, -0.27);
      hole.lineTo(zOuter, -0.08);
    }
    hole.closePath();
    outer.holes.push(hole);
  }

  const geo = new THREE.ExtrudeGeometry(outer, { depth: 0.14, bevelEnabled: false });
  geo.rotateY(Math.PI / 2);
  geo.translate(-0.07, 0, 0);
  geo.computeVertexNormals();
  return geo;
}

/* ============================================================================
 * 1. CABLE-STAYED BOX-GIRDER BRIDGE (system = 1)
 *    Matches reference illustration: Rectangular chamfered concrete pylons,
 *    dual-fan stay cables, surgical twin-cell box-girder + rebar/PT cutaway,
 *    excavated X-Ray pile cap + 6 deep bored shafts, EL +142.5m & SPAN 240m.
 * ============================================================================ */
const BRIDGE_CUT_L = -7.4;
const BRIDGE_CUT_MID = -5.5;
const BRIDGE_CUT_R = -3.5;

export function BridgeStructure() {
  const girderLeftGeo = useMemo(
    () => buildSweptProfileGeometry(BRIDGE_GIRDER_PROFILE, -12.5, BRIDGE_CUT_L, 18, bridgeGrade, alignmentZ),
    []
  );
  const girderRightGeo = useMemo(
    () => buildSweptProfileGeometry(BRIDGE_GIRDER_PROFILE, BRIDGE_CUT_R, 12.5, 36, bridgeGrade, alignmentZ),
    []
  );
  const xrayGirderGeo = useMemo(
    () => buildSweptProfileGeometry(BRIDGE_GIRDER_PROFILE, BRIDGE_CUT_MID, BRIDGE_CUT_R, 8, bridgeGrade, alignmentZ),
    []
  );
  const diaphragmGeo = useMemo(() => buildHollowDiaphragmGeometry(), []);

  useEffect(
    () => () => {
      girderLeftGeo.dispose();
      girderRightGeo.dispose();
      xrayGirderGeo.dispose();
      diaphragmGeo.dispose();
    },
    [girderLeftGeo, girderRightGeo, xrayGirderGeo, diaphragmGeo]
  );

  const {
    footingSolids,
    farPiles,
    concreteSolids,
    sculptedGeos,
    deckSweptGeos,
    roundPierCols,
    pierPlinths,
    potBearings,
    bearingPads,
    deckBarriers,
    expansionJoints,
    asphaltSlabs,
    laneMarks,
    steelAnchors,
    anchorTrumpets,
    gantryTubes,
    cables,
    rails,
    luminaires,
    riprapBoulders,
    rebarMembers,
    tendonMembers,
    ptAnchorPlates,
    sensorNodes,
    aviationBeacons,
    nearFoundationCenter,
    pylonApexAnchor,
    spanStart,
    spanEnd,
  } = useMemo(() => {
    const fList: Member[] = [];
    const farPileList: Member[] = [];
    const cList: Member[] = [];
    const sGeos: { geo: THREE.BufferGeometry; color: string; pos?: Point; rot?: Point }[] = [];
    const dSwept: { geo: THREE.BufferGeometry; color: string }[] = [];
    const pierColList: Member[] = [];
    const plinthList: Member[] = [];
    const potBearingList: Member[] = [];
    const bPads: Member[] = [];
    const barrierList: Member[] = [];
    const jointList: Member[] = [];
    const aList: Member[] = [];
    const mList: Member[] = [];
    const sList: Member[] = [];
    const trumpetList: Member[] = [];
    const gantryTubeList: Member[] = [];
    const cableList: Member[] = [];
    const railList: Member[] = [];
    const lampList: Member[] = [];
    const boulderList: Member[] = [];
    const rebarList: Member[] = [];
    const ptList: Member[] = [];
    const ptPlateList: Member[] = [];
    const sensors: Point[] = [];
    const beacons: Point[] = [];

    // 1. Twin Sculpted Chamfered-Octagonal A/H-Frame Concrete Pylons at x = -4.2 and x = +4.2
    for (const px of [-4.2, 4.2]) {
      const pz = alignmentZ(px);
      const baseY = terrainHeight(px, pz) - 0.12;
      const deckY = bridgeGrade(px);
      const topY = deckY + 3.65;
      const isNear = px < 0;

      for (const side of [-1, 1]) {
        const isCutawayLeg = isNear && side === 1;
        const botZ = pz + side * 0.96;
        const midZ = pz + side * 0.64;
        const topZ = pz + side * 0.44;
        const shoulderY = deckY + 2.15;
        const shoulderZ = THREE.MathUtils.lerp(midZ, topZ, (shoulderY - (deckY + 0.12)) / (topY - (deckY + 0.12)));

        if (!isCutawayLeg) {
          sGeos.push({
            geo: buildChamferedPylonLegGeometry([
              { center: [px, baseY + 0.1, botZ], width: 0.52, depth: 0.50, chamfer: 0.11 },
              { center: [px, baseY + 0.34, THREE.MathUtils.lerp(botZ, midZ, 0.08)], width: 0.40, depth: 0.38, chamfer: 0.09 },
              { center: [px, deckY + 0.12, midZ], width: 0.36, depth: 0.34, chamfer: 0.08 },
              { center: [px, shoulderY, shoulderZ], width: 0.32, depth: 0.30, chamfer: 0.07 },
              { center: [px, topY, topZ], width: 0.28, depth: 0.27, chamfer: 0.06 },
            ]),
            color: SCENE.concrete,
          });
          sGeos.push({
            geo: buildChamferedBlockGeometry(0.35, 0.15, 0.33, 0.06),
            color: SCENE.concreteLight,
            pos: [px, topY + 0.075, topZ],
          });
          // Architectural belt molding at deck + 1.18
          sGeos.push({
            geo: buildChamferedBlockGeometry(0.39, 0.07, 0.37, 0.06),
            color: SCENE.concreteLight,
            pos: [px, deckY + 1.18, THREE.MathUtils.lerp(midZ, topZ, 0.32)],
          });
          // Pylon base steel inspection access door hatch
          bPads.push({ center: [px + (isNear ? -0.19 : 0.19), baseY + 0.62, botZ - side * 0.04], size: [0.03, 0.28, 0.16] });
        } else {
          sGeos.push({
            geo: buildChamferedPylonLegGeometry([
              { center: [px, deckY + 0.72, midZ - 0.04], width: 0.35, depth: 0.33, chamfer: 0.08 },
              { center: [px, shoulderY, shoulderZ], width: 0.32, depth: 0.30, chamfer: 0.07 },
              { center: [px, topY, topZ], width: 0.28, depth: 0.27, chamfer: 0.06 },
            ]),
            color: SCENE.concrete,
          });
          sGeos.push({
            geo: buildChamferedBlockGeometry(0.39, 0.07, 0.37, 0.06),
            color: SCENE.concreteLight,
            pos: [px, deckY + 1.18, THREE.MathUtils.lerp(midZ, topZ, 0.32)],
          });
          sGeos.push({
            geo: buildChamferedBlockGeometry(0.35, 0.15, 0.33, 0.06),
            color: SCENE.concreteLight,
            pos: [px, topY + 0.075, topZ],
          });
          for (const rx of [-0.11, 0, 0.11]) {
            for (const rz of [-0.11, 0.11]) {
              rebarList.push(
                beam([px + rx, baseY + 0.05, botZ + rz], [px + rx, deckY + 0.15, midZ + rz], 0.015),
                beam([px + rx, deckY + 0.15, midZ + rz], [px + rx, deckY + 0.85, midZ - 0.04 + rz], 0.015)
              );
            }
          }
          for (let hStep = 0; hStep <= 10; hStep++) {
            const t = hStep / 10;
            const hy = THREE.MathUtils.lerp(baseY + 0.12, deckY + 0.78, t);
            const hz = THREE.MathUtils.lerp(botZ, midZ - 0.04, t);
            rebarList.push(...buildRebarCageMembers([px, hy, hz], [0.27, 0.04, 0.26], 1, 2, 2, 0.012));
          }
          // Vertical fiber-optic strain-sensor riser nodes along X-Ray pylon leg
          for (const st of [0.25, 0.55, 0.85]) {
            sensors.push([
              px + 0.16,
              THREE.MathUtils.lerp(baseY + 0.2, deckY + 0.72, st),
              THREE.MathUtils.lerp(botZ, midZ - 0.04, st) + 0.14,
            ]);
          }
        }
        // Pylon crown lightning-arrestor spire & aviation obstruction beacon (Tier 4)
        lampList.push(beam([px, topY + 0.16, topZ], [px, topY + 0.56, topZ], 0.016));
        beacons.push([px, topY + 0.58, topZ]);
      }

      // Sculpted lower pier-table hammerhead crossbeam, pot bearings, seismic shear keys & arched portal struts
      if (!isNear) {
        sGeos.push({
          geo: buildHammerheadPierCapGeometry(1.68, 0.34, 0.20, 0.44),
          color: SCENE.concrete,
          pos: [px, deckY - 0.44, pz],
        });
      } else {
        cList.push({ center: [px, deckY - 0.42, pz - 0.39], size: [0.44, 0.26, 0.78] });
        rebarList.push(...buildRebarCageMembers([px, deckY - 0.42, pz + 0.39], [0.38, 0.2, 0.78], 4, 2, 5, 0.014));
        ptList.push(
          beam([px, deckY - 0.42, pz - 0.65], [px, deckY - 0.42, pz + 0.68], 0.024),
          beam([px - 0.12, deckY - 0.42, pz - 0.65], [px - 0.12, deckY - 0.42, pz + 0.68], 0.024)
        );
      }
      bPads.push(
        { center: [px, deckY - 0.27, pz - 0.32], size: [0.28, 0.06, 0.28] },
        { center: [px, deckY - 0.27, pz + 0.32], size: [0.28, 0.06, 0.28] },
        // Seismic transverse wind-lock shear key pedestals
        { center: [px, deckY - 0.25, pz], size: [0.24, 0.12, 0.12] }
      );
      sGeos.push(
        {
          geo: buildArchedPortalBeamGeometry(1.12, 0.30, 0.42, 0.26),
          color: SCENE.concrete,
          pos: [px, deckY + 2.13, pz],
        },
        {
          geo: buildArchedPortalBeamGeometry(0.90, 0.22, 0.32, 0.22),
          color: SCENE.concreteLight,
          pos: [px, topY - 0.14, pz],
        },
      );

      // Dual-plane semi-harp stay cables (8 pairs per pylon side = 32 cables per pylon!) + angled steel anchor trumpets + damper sleeves
      const cableOffsets = [0.95, 1.58, 2.22, 2.86, 3.5, 4.14, 4.78, 5.42];
      const fanMidPoints: Record<string, Point[]> = {};
      cableOffsets.forEach((off, idx) => {
        const anchorY = deckY + 2.18 + idx * 0.185;
        const uMast = (anchorY - (deckY + 0.1)) / (topY - (deckY + 0.1));
        const legZOff = THREE.MathUtils.lerp(0.64, 0.44, Math.max(0, Math.min(1, uMast)));
        for (const dir of [-1, 1]) {
          const dx = px + dir * off;
          if (Math.abs(dx) > 10.6) continue;
          const dz = alignmentZ(dx);
          const dy = bridgeGrade(dx) + 0.03;
          for (const side of [-1, 1]) {
            const legZ = pz + side * legZOff;
            const deckAnchorZ = dz + side * 0.63;
            cableList.push(beam([px, anchorY, legZ], [dx, dy, deckAnchorZ], 0.017));
            // Angled cylindrical steel stay-cable trumpet at pylon anchorage
            const pEndX = THREE.MathUtils.lerp(px, dx, 0.09);
            const pEndY = THREE.MathUtils.lerp(anchorY, dy, 0.09);
            const pEndZ = THREE.MathUtils.lerp(legZ, deckAnchorZ, 0.09);
            trumpetList.push(beam([px, anchorY, legZ], [pEndX, pEndY, pEndZ], 0.056));
            // Cylindrical neoprene damper boot tube at deck anchorage
            const dEndX = THREE.MathUtils.lerp(dx, px, 0.12);
            const dEndY = THREE.MathUtils.lerp(dy, anchorY, 0.12);
            const dEndZ = THREE.MathUtils.lerp(deckAnchorZ, legZ, 0.12);
            trumpetList.push(beam([dx, dy, deckAnchorZ], [dEndX, dEndY, dEndZ], 0.044));
            const fanKey = `${dir}_${side}`;
            if (!fanMidPoints[fanKey]) fanMidPoints[fanKey] = [];
            fanMidPoints[fanKey].push([
              THREE.MathUtils.lerp(px, dx, 0.52),
              THREE.MathUtils.lerp(anchorY, dy, 0.52),
              THREE.MathUtils.lerp(legZ, deckAnchorZ, 0.52),
            ]);
          }
        }
      });
      // Formwork lift-joint architectural reveal bands along solid pylon shafts + maintenance ladder on inner mast
      for (const frac of [0.22, 0.44, 0.66, 0.88]) {
        const yBand = THREE.MathUtils.lerp(deckY + 0.15, topY - 0.15, frac);
        const zBandOff = THREE.MathUtils.lerp(0.64, 0.44, frac);
        const wBand = THREE.MathUtils.lerp(0.37, 0.30, frac);
        for (const side of [-1, 1]) {
          sGeos.push({
            geo: buildChamferedBlockGeometry(wBand + 0.02, 0.032, wBand, 0.05),
            color: SCENE.concreteDark,
            pos: [px, yBand, pz + side * zBandOff],
          });
        }
      }
      const ladX = px + (isNear ? 0.19 : -0.19);
      const ladZ0 = pz - 0.64;
      const ladZ1 = pz - 0.44;
      railList.push(
        beam([ladX, deckY + 0.2, ladZ0 - 0.04], [ladX, topY - 0.18, ladZ1 - 0.04], 0.011),
        beam([ladX, deckY + 0.2, ladZ0 + 0.04], [ladX, topY - 0.18, ladZ1 + 0.04], 0.011),
      );
      for (let rs = 0; rs < 11; rs++) {
        const rt = rs / 10;
        const ry = THREE.MathUtils.lerp(deckY + 0.28, topY - 0.28, rt);
        const rz = THREE.MathUtils.lerp(ladZ0, ladZ1, rt);
        railList.push(beam([ladX, ry, rz - 0.04], [ladX, ry, rz + 0.04], 0.008));
      }
      // Aerodynamic cross-tie vibration-damper cables linking adjacent stay cables across each fan
      for (const pts of Object.values(fanMidPoints)) {
        for (let ci = 0; ci < pts.length - 1; ci++) {
          cableList.push(beam(pts[ci], pts[ci + 1], 0.008));
        }
      }
    }

    // Under-deck steel inspection traveler gantry rail & open-lattice maintenance truss carriage (Tier 1)
    const travX = 0.55;
    const travZ = alignmentZ(travX);
    const travY = bridgeGrade(travX) - 0.54;
    bPads.push(
      beam([-3.6, bridgeGrade(-3.6) - 0.42, alignmentZ(-3.6) - 0.46], [3.6, bridgeGrade(3.6) - 0.42, alignmentZ(3.6) - 0.46], 0.028),
      beam([-3.6, bridgeGrade(-3.6) - 0.42, alignmentZ(-3.6) + 0.46], [3.6, bridgeGrade(3.6) - 0.42, alignmentZ(3.6) + 0.46], 0.028),
    );
    gantryTubeList.push(
      beam([travX - 0.2, travY, travZ - 0.66], [travX - 0.2, travY, travZ + 0.66], 0.026),
      beam([travX + 0.2, travY, travZ - 0.66], [travX + 0.2, travY, travZ + 0.66], 0.026),
      beam([travX - 0.2, travY + 0.14, travZ - 0.62], [travX - 0.2, travY + 0.14, travZ + 0.62], 0.02),
      beam([travX + 0.2, travY + 0.14, travZ - 0.62], [travX + 0.2, travY + 0.14, travZ + 0.62], 0.02),
      beam([travX - 0.2, travY, travZ - 0.48], [travX - 0.2, travY + 0.16, travZ - 0.48], 0.024),
      beam([travX - 0.2, travY, travZ + 0.48], [travX - 0.2, travY + 0.16, travZ + 0.48], 0.024),
      beam([travX + 0.2, travY, travZ - 0.48], [travX + 0.2, travY + 0.16, travZ - 0.48], 0.024),
      beam([travX + 0.2, travY, travZ + 0.48], [travX + 0.2, travY + 0.16, travZ + 0.48], 0.024),
      beam([travX - 0.2, travY, travZ - 0.48], [travX + 0.2, travY, travZ + 0.48], 0.018),
      beam([travX + 0.2, travY, travZ - 0.48], [travX - 0.2, travY, travZ + 0.48], 0.018),
    );

    // 2. Approach Viaduct Tapered Cylindrical Piers, Hammerhead Caps & Sloped Winged Abutments
    for (const px of [-8.8, 8.8]) {
      const pz = alignmentZ(px);
      const ty = terrainHeight(px, pz) - 0.15;
      const dy = bridgeGrade(px);
      const colH = Math.max(0.3, dy - 0.42 - ty);
      sGeos.push({
        geo: buildChamferedBlockGeometry(1.18, 0.32, 1.66, 0.14),
        color: SCENE.footing,
        pos: [px, ty + 0.14, pz],
      });
      for (const pOffX of [-0.32, 0.32]) {
        for (const pOffZ of [-0.46, 0.46]) {
          farPileList.push(
            { center: [px + pOffX, ty - 0.52, pz + pOffZ], size: [0.22, 1.05, 0.22] },
            { center: [px + pOffX, ty - 1.06, pz + pOffZ], size: [0.3, 0.12, 0.3] }
          );
        }
      }
      // Underground concrete grade tie-beam linking approach pier footing to winged abutment
      const abX = px < 0 ? -12.5 : 12.5;
      const abZ = alignmentZ(abX);
      const abY = terrainHeight(abX, abZ) - 0.1;
      fList.push(beam([px, ty + 0.06, pz], [abX, abY, abZ], 0.24, 0.22));
      for (const sOff of [-0.3, 0.3]) {
        pierColList.push({ center: [px, ty + 0.28 + colH * 0.5, pz + sOff], size: [0.36, colH, 0.36] });
        plinthList.push(
          { center: [px, ty + 0.34, pz + sOff], size: [0.46, 0.14, 0.46] },
          // Flared concrete column capital crown meeting hammerhead pier cap
          { center: [px, dy - 0.54, pz + sOff], size: [0.44, 0.12, 0.44] },
        );
      }
      if (colH > 0.72) {
        sGeos.push({
          geo: buildArchedPortalBeamGeometry(0.68, 0.16, 0.22, 0.22),
          color: SCENE.concreteLight,
          pos: [px, ty + 0.28 + colH * 0.48, pz],
        });
      }
      sGeos.push({
        geo: buildHammerheadPierCapGeometry(1.48, 0.32, 0.18, 0.44),
        color: SCENE.concrete,
        pos: [px, dy - 0.4, pz],
      });
      // Multi-plate flanged elastomeric pot-bearing stack (lower masonry plate + elastomer drum + upper sole plate)
      for (const bOff of [-0.32, 0.32]) {
        bPads.push(
          { center: [px, dy - 0.265, pz + bOff], size: [0.28, 0.025, 0.28] },
          { center: [px, dy - 0.195, pz + bOff], size: [0.26, 0.02, 0.26] },
        );
        potBearingList.push({ center: [px, dy - 0.23, pz + bOff], size: [0.22, 0.055, 0.22] });
      }
    }
    for (const ax of [-12.5, 12.5]) {
      const az = alignmentZ(ax);
      const ay = bridgeGrade(ax);
      const ty = terrainHeight(ax, az);
      const dir: 1 | -1 = ax < 0 ? -1 : 1;
      const abH = Math.max(0.75, ay - ty + 0.42);
      sGeos.push({
        geo: buildChamferedBlockGeometry(1.42, 0.32, 1.82, 0.16),
        color: SCENE.footing,
        pos: [ax + dir * 0.18, ty - 0.08, az],
      });
      sGeos.push({
        geo: buildSculptedAbutmentGeometry(dir, abH, 1.54, 0.96),
        color: SCENE.concrete,
        pos: [ax + dir * 0.1, (ay + ty) * 0.5 - 0.02, az],
      });
      sGeos.push(
        {
          geo: buildSlopedWingwallGeometry(dir, 1.05, 0.58, 0.2, 0.16),
          color: SCENE.concrete,
          pos: [ax + dir * 0.18, ay - 0.26, az - 0.7],
        },
        {
          geo: buildSlopedWingwallGeometry(dir, 1.05, 0.58, 0.2, 0.16),
          color: SCENE.concrete,
          pos: [ax + dir * 0.18, ay - 0.26, az + 0.7],
        },
      );
      // Embankment riprap slope protection boulders beside each abutment wingwall
      for (const side of [-1, 1]) {
        for (let b = 0; b < 5; b++) {
          const bx = ax - dir * (0.28 + (b % 3) * 0.22);
          const bz = az + side * (0.86 + Math.floor(b / 2) * 0.18);
          const by = terrainHeight(bx, bz) + 0.04;
          boulderList.push({
            center: [bx, by, bz],
            size: [0.16 + (b % 2) * 0.06, 0.12 + (b % 3) * 0.03, 0.16 + ((b + 1) % 2) * 0.06],
            rotation: [b * 0.5, b * 1.1, b * 0.3],
          });
        }
      }
      jointList.push({ center: [ax, ay + 0.025, az], size: [0.12, 0.04, 1.32] });
      // Approach transition sleeper slab behind abutment
      barrierList.push({ center: [ax + dir * 0.92, ay - 0.06, az], size: [1.1, 0.14, 1.36] });
    }
    for (const jx of [-4.2, 4.2]) {
      jointList.push({ center: [jx, bridgeGrade(jx) + 0.025, alignmentZ(jx)], size: [0.1, 0.04, 1.28] });
    }

    // Overhead Variable Message Sign (VMS) Tubular Steel Highway Gantry Portal on right approach (Tier 4)
    const vmsX = 7.4;
    const vmsZ = alignmentZ(vmsX);
    const vmsY = bridgeGrade(vmsX);
    gantryTubeList.push(
      beam([vmsX, vmsY + 0.02, vmsZ - 0.64], [vmsX, vmsY + 1.06, vmsZ - 0.64], 0.075),
      beam([vmsX, vmsY + 0.02, vmsZ + 0.64], [vmsX, vmsY + 1.06, vmsZ + 0.64], 0.075),
      beam([vmsX, vmsY + 0.98, vmsZ - 0.68], [vmsX, vmsY + 0.98, vmsZ + 0.68], 0.095),
    );
    sList.push(
      { center: [vmsX - 0.07, vmsY + 0.96, vmsZ + 0.22], size: [0.04, 0.26, 0.52] },
      { center: [vmsX - 0.07, vmsY + 0.96, vmsZ - 0.28], size: [0.04, 0.22, 0.36] }
    );
    beacons.push([vmsX, vmsY + 1.12, vmsZ - 0.58], [vmsX, vmsY + 1.12, vmsZ + 0.58]);

    // 3. Seamless Continuous Swept New-Jersey Barriers & Aerodynamic Deck-Edge Wind Fairings
    for (const [x0, x1, segs] of [[-22, BRIDGE_CUT_L, 28], [BRIDGE_CUT_R, 22, 48]] as [number, number, number][]) {
      dSwept.push(
        { geo: buildSweptClosedProfileGeometry(newJerseyBarrierProfile(0, 0.125, 0.082, 0.03), x0, x1, segs, bridgeGrade, alignmentZ), color: SCENE.concreteLight },
        { geo: buildSweptClosedProfileGeometry(newJerseyBarrierProfile(-0.61, 0.135, 0.092, 0.034), x0, x1, segs, bridgeGrade, alignmentZ), color: SCENE.concreteLight },
        { geo: buildSweptClosedProfileGeometry(newJerseyBarrierProfile(0.61, 0.135, 0.092, 0.034), x0, x1, segs, bridgeGrade, alignmentZ), color: SCENE.concreteLight },
      );
    }
    for (const [x0, x1, segs] of [[-11.8, BRIDGE_CUT_L, 12], [BRIDGE_CUT_R, 11.8, 30]] as [number, number, number][]) {
      dSwept.push(
        { geo: buildSweptClosedProfileGeometry(deckWindFairingProfile(-1), x0, x1, segs, bridgeGrade, alignmentZ), color: SCENE.concreteLight },
        { geo: buildSweptClosedProfileGeometry(deckWindFairingProfile(1), x0, x1, segs, bridgeGrade, alignmentZ), color: SCENE.concreteLight },
      );
    }

    // Segmented Asphalt Carriageway, Luminaires & Approach Roadways
    for (let x = -22; x < 22; x += 0.55) {
      const mx = x + 0.275;
      const z = alignmentZ(mx);
      const y = bridgeGrade(mx);
      const yaw = -Math.atan(0.005 * mx);
      const rot: Point = [0, yaw, Math.atan(0.02)];
      const inCutaway = mx > BRIDGE_CUT_L && mx < BRIDGE_CUT_R;
      const inSteppedCut = mx > BRIDGE_CUT_L && mx <= BRIDGE_CUT_MID;

      if (!inCutaway) {
        aList.push(
          { center: [mx, y + 0.016, z - 0.29], size: [0.56, 0.03, 0.48], rotation: rot },
          { center: [mx, y + 0.016, z + 0.29], size: [0.56, 0.03, 0.48], rotation: rot }
        );
        if (Math.abs(mx) <= 12.5) {
          for (const side of [-1, 1]) {
            railList.push(
              { center: [x, bridgeGrade(x) + 0.18, alignmentZ(x) + side * 0.63], size: [0.018, 0.16, 0.018] },
              beam(
                [x, bridgeGrade(x) + 0.25, alignmentZ(x) + side * 0.63],
                [x + 0.55, bridgeGrade(x + 0.55) + 0.25, alignmentZ(x + 0.55) + side * 0.63],
                0.018
              )
            );
          }
          if (Math.round((x + 22) / 0.55) % 4 === 0) {
            for (const side of [-1, 1]) {
              const lx = mx;
              const lz = z + side * 0.62;
              lampList.push(
                beam([lx, y + 0.12, lz], [lx, y + 0.60, lz], 0.022),
                beam([lx, y + 0.60, lz], [lx, y + 0.69, lz - side * 0.08], 0.019),
                beam([lx, y + 0.69, lz - side * 0.08], [lx, y + 0.72, lz - side * 0.19], 0.016)
              );
              // Cobra-head luminaire fixture housing
              sList.push({ center: [lx, y + 0.72, lz - side * 0.21], size: [0.07, 0.028, 0.11] });
            }
          }
          // Kerb drainage scupper grates
          if (Math.abs(mx) <= 11.4 && Math.round((x + 22) / 0.55) % 3 === 0) {
            jointList.push(
              { center: [mx, y + 0.024, z - 0.55], size: [0.14, 0.02, 0.06], rotation: rot },
              { center: [mx, y + 0.024, z + 0.55], size: [0.14, 0.02, 0.06], rotation: rot }
            );
          }
        }
        if (Math.round((x + 22) / 0.55) % 2 === 0) {
          mList.push(
            { center: [mx, y + 0.034, z - 0.29], size: [0.28, 0.008, 0.024], rotation: rot },
            { center: [mx, y + 0.034, z + 0.29], size: [0.28, 0.008, 0.024], rotation: rot }
          );
        }
      } else if (inSteppedCut) {
        aList.push({ center: [mx, y + 0.016, z - 0.31], size: [0.56, 0.03, 0.44], rotation: rot });
        barrierList.push(
          { center: [mx, y - 0.17, z], size: [0.56, 0.32, 0.08], rotation: rot },
          { center: [mx, y - 0.32, z + 0.16], size: [0.56, 0.045, 0.34], rotation: rot },
          { center: [mx, y + 0.065, z - 0.61], size: [0.56, 0.12, 0.08], rotation: rot }
        );
      }
    }

    // 4. Dense 3D Rebar Cage + Web Shear Stirrups + Parabolic PT Tendon Ducts inside X-Ray Box-Girder Cutaway
    const xMid = (BRIDGE_CUT_MID + BRIDGE_CUT_R) * 0.5;
    rebarList.push(
      ...buildRebarCageMembers(
        [xMid, bridgeGrade(xMid) - 0.16, alignmentZ(xMid)],
        [BRIDGE_CUT_R - BRIDGE_CUT_MID - 0.08, 0.28, 1.18],
        12,
        3,
        8,
        0.015,
        [0, -Math.atan(0.005 * xMid), Math.atan(0.02)]
      ),
      // Central longitudinal spine web shear cage
      ...buildRebarCageMembers(
        [xMid, bridgeGrade(xMid) - 0.17, alignmentZ(xMid)],
        [BRIDGE_CUT_R - BRIDGE_CUT_MID - 0.12, 0.26, 0.12],
        10,
        3,
        2,
        0.013,
        [0, -Math.atan(0.005 * xMid), Math.atan(0.02)]
      )
    );
    // 6 curved parabolic PT tendon ducts sweeping up toward pylon pier-table + anchorage blisters
    for (const tz of [-0.46, -0.26, -0.1, 0.1, 0.26, 0.46]) {
      const segs = 10;
      for (let i = 0; i < segs; i++) {
        const xa = THREE.MathUtils.lerp(BRIDGE_CUT_L + 0.12, BRIDGE_CUT_R - 0.04, i / segs);
        const xb = THREE.MathUtils.lerp(BRIDGE_CUT_L + 0.12, BRIDGE_CUT_R - 0.04, (i + 1) / segs);
        const drapeA = -0.23 + 0.16 * Math.pow((xa - BRIDGE_CUT_L) / (BRIDGE_CUT_R - BRIDGE_CUT_L), 2);
        const drapeB = -0.23 + 0.16 * Math.pow((xb - BRIDGE_CUT_L) / (BRIDGE_CUT_R - BRIDGE_CUT_L), 2);
        ptList.push(beam([xa, bridgeGrade(xa) + drapeA, alignmentZ(xa) + tz], [xb, bridgeGrade(xb) + drapeB, alignmentZ(xb) + tz], 0.025));
      }
      // Steel PT anchorage bearing plates & wedge blisters on hollow diaphragm faces
      for (const dx of [-7.25, -6.4, -5.55]) {
        const drapeD = -0.23 + 0.16 * Math.pow((dx - BRIDGE_CUT_L) / (BRIDGE_CUT_R - BRIDGE_CUT_L), 2);
        ptPlateList.push({
          center: [dx, bridgeGrade(dx) + drapeD, alignmentZ(dx) + tz],
          size: [0.06, 0.075, 0.075],
        });
      }
    }
    sensors.push(
      [-7.25, bridgeGrade(-7.25) - 0.12, alignmentZ(-7.25) + 0.26],
      [-7.25, bridgeGrade(-7.25) - 0.12, alignmentZ(-7.25) - 0.26],
      [-6.4, bridgeGrade(-6.4) - 0.14, alignmentZ(-6.4) + 0.26],
      [-5.55, bridgeGrade(-5.55) - 0.1, alignmentZ(-5.55) + 0.44],
      [-4.2, bridgeGrade(-4.2) - 0.42, alignmentZ(-4.2) + 0.7]
    );

    const nearPz = alignmentZ(-4.2);
    const nearBaseY = terrainHeight(-4.2, nearPz) + 0.12;
    const farPz = alignmentZ(4.2);
    const farBaseY = terrainHeight(4.2, farPz) + 0.04;
    sGeos.push(
      {
        geo: buildCutwaterPedestalGeometry(1.76, 2.68, 0.44),
        color: SCENE.footing,
        pos: [4.2, farBaseY + 0.08, farPz],
      },
      // Hydrodynamic pointed river-scour protection collar around far pylon cutwater
      {
        geo: buildCutwaterPedestalGeometry(2.14, 3.06, 0.14),
        color: SCENE.footing,
        pos: [4.2, farBaseY - 0.18, farPz],
      },
    );
    for (const pOffX of [-0.46, 0.46]) {
      for (const pOffZ of [-0.72, 0, 0.72]) {
        farPileList.push(
          { center: [4.2 + pOffX, farBaseY - 0.68, farPz + pOffZ], size: [0.26, 1.25, 0.26] },
          { center: [4.2 + pOffX, farBaseY - 1.32, farPz + pOffZ], size: [0.36, 0.14, 0.36] }
        );
      }
    }

    return {
      footingSolids: fList,
      farPiles: farPileList,
      concreteSolids: cList,
      sculptedGeos: sGeos,
      deckSweptGeos: dSwept,
      roundPierCols: pierColList,
      pierPlinths: plinthList,
      potBearings: potBearingList,
      bearingPads: bPads,
      deckBarriers: barrierList,
      expansionJoints: jointList,
      asphaltSlabs: aList,
      laneMarks: mList,
      steelAnchors: sList,
      anchorTrumpets: trumpetList,
      gantryTubes: gantryTubeList,
      cables: cableList,
      rails: railList,
      luminaires: lampList,
      riprapBoulders: boulderList,
      rebarMembers: rebarList,
      tendonMembers: ptList,
      ptAnchorPlates: ptPlateList,
      sensorNodes: sensors,
      aviationBeacons: beacons,
      nearFoundationCenter: [-4.2, nearBaseY, nearPz] as Point,
      pylonApexAnchor: [-4.2, bridgeGrade(-4.2) + 3.74, nearPz + 0.44] as Point,
      spanStart: [-4.2, nearBaseY + 0.28, nearPz + 1.38] as Point,
      spanEnd: [4.2, farBaseY + 0.36, farPz + 1.38] as Point,
    };
  }, []);

  useEffect(
    () => () => {
      sculptedGeos.forEach((item) => item.geo.dispose());
      deckSweptGeos.forEach((item) => item.geo.dispose());
    },
    [sculptedGeos, deckSweptGeos],
  );

  return (
    <group>
      {/* Tier 0: Subsurface Excavated X-Ray Pile Cap, Corrugated Cofferdam, River Cutwater & Riprap */}
      <group userData={{ bimTier: 0 }}>
        <BoredPileFoundation
          center={nearFoundationCenter}
          capSize={[1.75, 0.48, 2.45]}
          pileCountX={2}
          pileCountZ={3}
          pileDepth={1.45}
          pileRadius={0.14}
        />
        <CadBoxes items={footingSolids} color={SCENE.footing} edgeOpacity={0.2} />
        <TaperedMembers items={farPiles} color={SCENE.concreteDark} roughness={0.82} radialSegments={16} />
        <TaperedMembers items={riprapBoulders} color={SCENE.concreteDark} roughness={0.95} radialSegments={7} />
      </group>

      {/* Tier 1: Sculpted Chamfered Pylons, Arched Portal Struts, Hammerhead Caps, Tapered Piers, Cutwaters & Abutments */}
      <group userData={{ bimTier: 1 }}>
        {sculptedGeos.map((item, idx) => (
          <CadSolid
            key={idx}
            geometry={item.geo}
            color={item.color}
            position={item.pos}
            rotation={item.rot}
            edgeOpacity={0.24}
            thresholdAngle={26}
          />
        ))}
        <CadBoxes items={concreteSolids} color={SCENE.concrete} edgeOpacity={0.22} />
        <TaperedMembers items={roundPierCols} color={SCENE.concrete} topScale={0.88} radialSegments={18} />
        <TaperedMembers items={pierPlinths} color={SCENE.concreteLight} topScale={0.82} radialSegments={18} />
        <TaperedMembers items={potBearings} color={SCENE.steel} textureKind="steel" metalness={0.8} roughness={0.28} radialSegments={16} />
        <CadBoxes items={bearingPads} color={SCENE.steel} textureKind="steel" metalness={0.78} roughness={0.3} edgeOpacity={0.2} />
      </group>

      {/* Tier 2: Internal 3D Rebar Cage, Parabolic PT Tendon Ducts, X-Ray Cutaways & Hollow Diaphragms */}
      <group userData={{ bimTier: 2 }}>
        {[-7.25, -6.4, -5.55].map((dx) => (
          <CadSolid
            key={dx}
            geometry={diaphragmGeo}
            color={SCENE.concreteLight}
            position={[dx, bridgeGrade(dx), alignmentZ(dx)]}
            rotation={[0, -Math.atan(0.005 * dx), Math.atan(0.02)]}
          />
        ))}
        <XRayVolume geometry={xrayGirderGeo} opacity={0.22} wireOpacity={0.88} />
        <XRayBox
          center={[-4.2, (nearFoundationCenter[1] + bridgeGrade(-4.2) + 0.72) * 0.5, nearFoundationCenter[2] + 0.78]}
          size={[0.38, bridgeGrade(-4.2) + 0.72 - nearFoundationCenter[1], 0.38]}
          rotation={[-0.08, 0, 0]}
          opacity={0.22}
        />
        <TaperedMembers items={rebarMembers} color={SCENE.xrayRebar} metalness={0.35} roughness={0.34} radialSegments={6} castShadow={false} />
        <TaperedMembers items={tendonMembers} color={SCENE.tealBright} metalness={0.45} roughness={0.28} radialSegments={8} castShadow={false} />
        <CadBoxes items={ptAnchorPlates} color={SCENE.steel} textureKind="steel" metalness={0.78} roughness={0.32} />
        {sensorNodes.map((pt, idx) => (
          <mesh key={idx} position={pt}>
            <sphereGeometry args={[0.055, 10, 10]} />
            <meshBasicMaterial color={SCENE.datumOrange} />
          </mesh>
        ))}
      </group>

      {/* Tier 3: Seamless Trapezoidal Box-Girder Decks, Swept New-Jersey Barriers, Wind Fairings & Asphalt */}
      <group userData={{ bimTier: 3 }}>
        <CadSolid geometry={girderLeftGeo} color={SCENE.concrete} edgeOpacity={0.22} thresholdAngle={26} />
        <CadSolid geometry={girderRightGeo} color={SCENE.concrete} edgeOpacity={0.22} thresholdAngle={26} />
        {deckSweptGeos.map((item, idx) => (
          <CadSolid key={idx} geometry={item.geo} color={item.color} edgeOpacity={0.2} thresholdAngle={28} />
        ))}
        <CadBoxes items={deckBarriers} color={SCENE.concreteLight} edgeOpacity={0.2} />
        <CadBoxes items={expansionJoints} color={SCENE.steel} textureKind="steel" metalness={0.78} roughness={0.28} edges={false} />
        <CadBoxes items={asphaltSlabs} color={SCENE.asphalt} textureKind="asphalt" roughness={0.92} edges={false} />
        <CadBoxes items={laneMarks} color={SCENE.laneMark} edges={false} castShadow={false} />
      </group>

      {/* Tier 4: Outer Envelope — Dual-Plane Stay Cables, Angled Anchor Trumpets, Tubular VMS Gantry, Handrails & Beacons */}
      <group userData={{ bimTier: 4 }}>
        <CadBoxes items={steelAnchors} color={SCENE.steel} textureKind="steel" metalness={0.78} roughness={0.3} edgeOpacity={0.2} />
        <TaperedMembers items={anchorTrumpets} color={SCENE.steel} textureKind="steel" metalness={0.82} roughness={0.26} radialSegments={10} />
        <TaperedMembers items={gantryTubes} color={SCENE.steel} textureKind="steel" metalness={0.8} roughness={0.28} radialSegments={12} />
        <TaperedMembers items={cables} color={SCENE.cable} metalness={0.82} roughness={0.24} textureKind="steel" radialSegments={8} />
        <TaperedMembers items={rails} color={SCENE.hardware} metalness={0.76} roughness={0.3} textureKind="hardware" radialSegments={8} />
        <TaperedMembers items={luminaires} color={SCENE.steel} metalness={0.78} roughness={0.28} textureKind="steel" radialSegments={10} />
        {aviationBeacons.map((pt, idx) => (
          <mesh key={idx} position={pt}>
            <sphereGeometry args={[0.048, 10, 10]} />
            <meshBasicMaterial color={SCENE.datumOrange} />
          </mesh>
        ))}
      </group>

      {/* 3D Architectural Engineering Callouts (Matching Reference Illustration) */}
      <CadElevationCallout anchor={pylonApexAnchor} offset={[2.25, 0, 0]} label="EL +142.5m" />
      <CadSpanDimension start={spanStart} end={spanEnd} witnessOffset={[0, 0, 0.9]} label="SPAN 240m" />
    </group>
  );
}

/* ============================================================================
 * 2. TWIN-RIB CONCRETE BOX-ARCH HIGHWAY VIADUCT & CORRIDOR (system = 0)
 *    Sculpted parabolic twin arch ribs, open spandrel columns, terraced MSE
 *    retaining walls, stepped multi-layer pavement + arch rebar X-Ray cutaway,
 *    and deep bored foundation shafts.
 * ============================================================================ */
export function RoadStructure() {
  const riverMidX = Math.sin(roadZ(0) * 0.24) * 1.5;
  const ARCH_HALF = 4.6;
  const CUT_L = riverMidX - 4.5;
  const CUT_R = riverMidX - 1.1;

  const {
    archSegments,
    archRibGeos,
    archTubeStruts,
    spandrelCols,
    spandrelShafts,
    bearingPads,
    concreteDeck,
    precastGirders,
    expansionJoints,
    retainingWalls,
    farPiles,
    asphaltLanes,
    subbaseLayers,
    laneMarks,
    guardrails,
    gantryAndLamps,
    rebarMembers,
    ptTendons,
    sensorNodes,
    envelopeBeacons,
    xrayBlocks,
    foundationCenter,
    crestCallout,
    archSpanStart,
    archSpanEnd,
  } = useMemo(() => {
    const arches: Member[] = [];
    const spandrels: Member[] = [];
    const spandrelCyls: Member[] = [];
    const bearings: Member[] = [];
    const deckBlocks: Member[] = [];
    const girders: Member[] = [];
    const joints: Member[] = [];
    const walls: Member[] = [];
    const farPileList: Member[] = [];
    const asphalt: Member[] = [];
    const subbase: Member[] = [];
    const marks: Member[] = [];
    const rails: Member[] = [];
    const gantries: Member[] = [];
    const rebar: Member[] = [];
    const tendons: Member[] = [];
    const sensors: Point[] = [];
    const envBeacons: Point[] = [];
    const xrays: { center: Point; size: Point; rotation?: Point }[] = [];

    const archY = (x: number) => {
      const u = (x - riverMidX) / ARCH_HALF;
      return roadGrade(x) - 1.55 + 1.28 * (1 - u * u);
    };

    // 1. Twin Seamless Swept Parabolic Concrete Box-Arch Ribs + Tubular Transverse K-Bracing
    const archSteps = 20;
    const archProf = (zOff: number): [number, number][] => [
      [zOff - 0.13, -0.14],
      [zOff + 0.13, -0.14],
      [zOff + 0.15, -0.09],
      [zOff + 0.15, 0.09],
      [zOff + 0.13, 0.14],
      [zOff - 0.13, 0.14],
      [zOff - 0.15, 0.09],
      [zOff - 0.15, -0.09],
    ];
    const archSweptGeos: THREE.BufferGeometry[] = [
      buildSweptClosedProfileGeometry(archProf(-0.42), riverMidX - ARCH_HALF, riverMidX + ARCH_HALF, 36, archY, roadZ),
      buildSweptClosedProfileGeometry(archProf(0.42), riverMidX - ARCH_HALF, CUT_L, 14, archY, roadZ),
      buildSweptClosedProfileGeometry(archProf(0.42), CUT_R, riverMidX + ARCH_HALF, 20, archY, roadZ),
    ];
    const archStruts: Member[] = [];
    for (let i = 0; i < archSteps; i++) {
      const x1 = riverMidX - ARCH_HALF + (2 * ARCH_HALF * i) / archSteps;
      const x2 = riverMidX - ARCH_HALF + (2 * ARCH_HALF * (i + 1)) / archSteps;
      const mx = (x1 + x2) * 0.5;
      const y1 = archY(x1);
      const y2 = archY(x2);
      const z1 = roadZ(x1);
      const z2 = roadZ(x2);

      if (mx >= CUT_L && mx <= CUT_R) {
        const rib = beam([x1, y1, z1 + 0.42], [x2, y2, z2 + 0.42], 0.24, 0.28);
        xrays.push(rib);
        rebar.push(...buildRebarCageMembers(rib.center, [0.2, rib.size[1] * 0.94, 0.22], 2, 4, 2, 0.014, rib.rotation));
      }
      if (i % 2 === 1) {
        archStruts.push(beam([mx, (y1 + y2) * 0.5, (z1 + z2) * 0.5 - 0.4], [mx, (y1 + y2) * 0.5, (z1 + z2) * 0.5 + 0.4], 0.16));
        if (i < archSteps - 1) {
          const xNext = riverMidX - ARCH_HALF + (2 * ARCH_HALF * (i + 2)) / archSteps;
          const yNext = archY(xNext);
          const zNext = roadZ(xNext);
          archStruts.push(
            beam([x1, y1, z1 - 0.38], [xNext, yNext, zNext + 0.38], 0.075),
            beam([x1, y1, z1 + 0.38], [xNext, yNext, zNext - 0.38], 0.075),
          );
        }
      }
    }

    // 2. Vertical Spandrel Columns, Haunched Capitals, Bent Cap Crossbeams & Elastomeric Bearings
    for (let sx = riverMidX - 4.0; sx <= riverMidX + 4.01; sx += 0.9) {
      const ay = archY(sx);
      const dy = roadGrade(sx) - 0.16;
      if (dy - ay > 0.14) {
        const sz = roadZ(sx);
        for (const side of [-0.42, 0.42]) {
          const isCutCol = side > 0 && sx >= CUT_L && sx <= CUT_R;
          const col: Member = { center: [sx, (ay + dy) * 0.5, sz + side], size: [0.18, dy - ay, 0.2] };
          if (!isCutCol) {
            spandrelCyls.push(col);
            // Sculpted tapered column capital beneath bent cap
            spandrelCyls.push({ center: [sx, dy - 0.14, sz + side], size: [0.27, 0.1, 0.27] });
          } else {
            xrays.push(col);
            rebar.push(...buildRebarCageMembers(col.center, [0.14, col.size[1], 0.15], 2, 3, 2, 0.013));
          }
          bearings.push({ center: [sx, dy + 0.03, sz + side], size: [0.2, 0.04, 0.2] });
        }
        spandrels.push({ center: [sx, dy - 0.04, sz], size: [0.22, 0.16, 1.24] });
        // Transverse precast cross-diaphragm between longitudinal I-girders
        if (sx < CUT_L + 0.9 || sx > CUT_R) {
          girders.push({ center: [sx, roadGrade(sx) - 0.15, sz], size: [0.08, 0.12, 0.96] });
        }
      }
    }

    // Far thrust abutment + deep piles + arch skewback thrust pedestals; near thrust abutment has X-Ray + BoredPileFoundation!
    for (const sideDir of [-1, 1]) {
      const ax = riverMidX + sideDir * (ARCH_HALF + 0.18);
      const az = roadZ(ax);
      const ay = roadGrade(ax);
      const ty = terrainHeight(ax, az);
      // Steel finger-plate expansion joint at each arch abutment
      joints.push({ center: [ax, ay + 0.03, az], size: [0.12, 0.04, 1.3] });
      // Sculpted concrete arch skewback thrust pedestals at arch springlines
      for (const sSide of [-0.42, 0.42]) {
        walls.push({
          center: [riverMidX + sideDir * (ARCH_HALF - 0.05), archY(riverMidX + sideDir * ARCH_HALF) - 0.08, roadZ(ax) + sSide],
          size: [0.46, 0.36, 0.38],
        });
      }
      if (sideDir > 0) {
        walls.push(
          { center: [ax, (ay + ty) * 0.5 - 0.1, az], size: [0.85, Math.max(0.85, ay - ty + 0.55), 1.58] },
          { center: [ax, ty - 0.12, az], size: [1.45, 0.36, 1.92] },
          { center: [ax, ty - 0.32, az], size: [1.75, 0.12, 2.22] }
        );
        for (const pxOff of [-0.4, 0.4]) {
          for (const pzOff of [-0.55, 0, 0.55]) {
            farPileList.push(
              { center: [ax + pxOff, ty - 0.78, az + pzOff], size: [0.24, 1.15, 0.24] },
              { center: [ax + pxOff, ty - 1.38, az + pzOff], size: [0.34, 0.14, 0.34] }
            );
          }
        }
      } else {
        walls.push({ center: [ax, (ay + ty) * 0.5 - 0.1, az - 0.38], size: [0.85, Math.max(0.85, ay - ty + 0.55), 0.78] });
        const hAbut = Math.max(0.85, ay - ty + 0.55);
        xrays.push({ center: [ax, (ay + ty) * 0.5 - 0.1, az + 0.38], size: [0.85, hAbut, 0.78] });
        rebar.push(...buildRebarCageMembers([ax, (ay + ty) * 0.5 - 0.1, az + 0.38], [0.74, hAbut * 0.9, 0.68], 4, 4, 4, 0.015));
      }
    }

    // Continuous longitudinal precast I-girders supporting the viaduct deck over the arch span
    for (const gzOff of [-0.44, -0.15, 0.15, 0.44]) {
      for (let gx = riverMidX - ARCH_HALF; gx < riverMidX + ARCH_HALF - 0.05; gx += 0.92) {
        const gmx = gx + 0.46;
        if (gzOff > 0 && gmx >= CUT_L + 1.1 && gmx <= CUT_R) continue;
        girders.push(
          beam(
            [gx, roadGrade(gx) - 0.15, roadZ(gx) + gzOff],
            [gx + 0.92, roadGrade(gx + 0.92) - 0.15, roadZ(gx + 0.92) + gzOff],
            0.09,
            0.13
          )
        );
      }
    }

    // Draped longitudinal & transverse PT deck tendons across cutaway window
    for (const tzOff of [0.14, 0.32, 0.5]) {
      tendons.push(
        beam([CUT_L + 0.15, roadGrade(CUT_L + 0.15) - 0.06, roadZ(CUT_L + 0.15) + tzOff], [CUT_R - 0.1, roadGrade(CUT_R - 0.1) - 0.06, roadZ(CUT_R - 0.1) + tzOff], 0.022)
      );
      sensors.push([CUT_L + 0.15, roadGrade(CUT_L + 0.15) - 0.06, roadZ(CUT_L + 0.15) + tzOff]);
    }

    // Overhead 3D Boxed Lattice Highway Sign Truss Gantry & Corridor Luminaires (Tier 4 Outer Envelope)
    const gx = riverMidX + 2.4;
    const gz = roadZ(gx);
    const gy = roadGrade(gx);
    gantries.push(
      beam([gx - 0.08, gy + 0.08, gz - 0.66], [gx - 0.08, gy + 1.02, gz - 0.66], 0.032),
      beam([gx + 0.08, gy + 0.08, gz - 0.66], [gx + 0.08, gy + 1.02, gz - 0.66], 0.032),
      beam([gx - 0.08, gy + 0.08, gz + 0.66], [gx - 0.08, gy + 1.02, gz + 0.66], 0.032),
      beam([gx + 0.08, gy + 0.08, gz + 0.66], [gx + 0.08, gy + 1.02, gz + 0.66], 0.032),
      beam([gx - 0.08, gy + 1.0, gz - 0.68], [gx - 0.08, gy + 1.0, gz + 0.68], 0.028),
      beam([gx + 0.08, gy + 1.0, gz - 0.68], [gx + 0.08, gy + 1.0, gz + 0.68], 0.028),
      beam([gx - 0.08, gy + 0.82, gz - 0.68], [gx - 0.08, gy + 0.82, gz + 0.68], 0.026),
      beam([gx + 0.08, gy + 0.82, gz - 0.68], [gx + 0.08, gy + 0.82, gz + 0.68], 0.026),
      // Dual directional overhead highway sign panels
      { center: [gx - 0.1, gy + 0.91, gz + 0.28], size: [0.04, 0.28, 0.54] },
      { center: [gx - 0.1, gy + 0.91, gz - 0.3], size: [0.04, 0.24, 0.42] }
    );
    // Diagonal lattice web bracing along the overhead sign truss
    for (let gi = -3; gi <= 2; gi++) {
      const za = gz + gi * 0.22;
      const zb = gz + (gi + 1) * 0.22;
      gantries.push(beam([gx - 0.08, gy + 0.82, za], [gx - 0.08, gy + 1.0, zb], 0.014));
      gantries.push(beam([gx + 0.08, gy + 1.0, za], [gx + 0.08, gy + 0.82, zb], 0.014));
    }
    envBeacons.push([gx, gy + 1.08, gz - 0.62], [gx, gy + 1.08, gz + 0.62]);
    // Shoulder SOS emergency call-box pedestals
    for (const sosX of [riverMidX - 6.8, riverMidX + 6.8]) {
      const sz = roadZ(sosX);
      const sy = roadGrade(sosX);
      gantries.push({ center: [sosX, sy + 0.24, sz + 0.66], size: [0.08, 0.34, 0.08] });
      envBeacons.push([sosX, sy + 0.44, sz + 0.66]);
    }

    // 3. Divided 4-Lane Carriageway, MSE Retaining Walls & Multi-Layer Pavement Cutaway
    for (let x = -19; x < 19; x += 0.6) {
      const mx = x + 0.3;
      const z = roadZ(mx);
      const y = roadGrade(mx);
      const yaw = -Math.atan(0.005 * mx);
      const rot: Point = [0, yaw, 0];
      const overArch = Math.abs(mx - riverMidX) <= ARCH_HALF + 0.2;
      const inCut = mx >= CUT_L && mx <= CUT_R;

      if (!overArch) {
        for (const side of [-1, 1]) {
          const wz = z + side * 0.68;
          const ty = terrainHeight(mx, wz);
          const diff = y - ty;
          if (diff > 0.16) {
            walls.push(
              { center: [mx, (y + ty) * 0.5 - 0.06, wz], size: [0.61, diff + 0.16, 0.14], rotation: rot },
              { center: [mx, ty - 0.04, wz + side * 0.08], size: [0.61, 0.12, 0.28], rotation: rot }
            );
          } else {
            walls.push({ center: [mx, y + 0.06, wz], size: [0.61, 0.24, 0.12], rotation: rot });
          }
        }
      }

      if (!inCut) {
        deckBlocks.push({ center: [mx, y - 0.08, z], size: [0.61, 0.14, 1.36], rotation: rot });
        subbase.push({ center: [mx, y - 0.005, z], size: [0.61, 0.024, 1.24], rotation: rot });
        asphalt.push(
          { center: [mx, y + 0.018, z - 0.31], size: [0.61, 0.032, 0.52], rotation: rot },
          { center: [mx, y + 0.018, z + 0.31], size: [0.61, 0.032, 0.52], rotation: rot }
        );
        deckBlocks.push(
          { center: [mx, y + 0.06, z], size: [0.61, 0.1, 0.075], rotation: rot },
          { center: [mx, y + 0.06, z - 0.63], size: [0.61, 0.11, 0.08], rotation: rot },
          { center: [mx, y + 0.06, z + 0.63], size: [0.61, 0.11, 0.08], rotation: rot }
        );
        for (const side of [-1, 1]) {
          rails.push(
            { center: [x, roadGrade(x) + 0.16, roadZ(x) + side * 0.64], size: [0.018, 0.14, 0.018] },
            beam(
              [x, roadGrade(x) + 0.22, roadZ(x) + side * 0.64],
              [x + 0.6, roadGrade(x + 0.6) + 0.22, roadZ(x + 0.6) + side * 0.64],
              0.02
            )
          );
        }
        if (Math.abs(mx - riverMidX) < 10 && Math.round((x + 19) / 0.6) % 5 === 0) {
          gantries.push(
            beam([mx, y + 0.11, z - 0.63], [mx, y + 0.62, z - 0.63], 0.022),
            beam([mx, y + 0.62, z - 0.63], [mx, y + 0.68, z - 0.44], 0.018),
            { center: [mx, y + 0.68, z - 0.42], size: [0.065, 0.03, 0.1] }
          );
        }
        // Highway curve chevron delineator posts along outer embankment shoulder
        if (!overArch && Math.abs(mx - riverMidX) < 13 && Math.round((x + 19) / 0.6) % 4 === 0) {
          gantries.push({ center: [mx, y + 0.22, z + 0.65], size: [0.03, 0.22, 0.06], rotation: rot });
        }
        if (Math.round((x + 19) / 0.6) % 2 === 0) {
          marks.push(
            { center: [mx, y + 0.037, z - 0.31], size: [0.3, 0.008, 0.024], rotation: rot },
            { center: [mx, y + 0.037, z + 0.31], size: [0.3, 0.008, 0.024], rotation: rot }
          );
        }
      } else {
        deckBlocks.push(
          { center: [mx, y - 0.08, z - 0.34], size: [0.61, 0.14, 0.66], rotation: rot },
          { center: [mx, y + 0.06, z - 0.63], size: [0.61, 0.11, 0.08], rotation: rot }
        );
        asphalt.push({ center: [mx, y + 0.018, z - 0.31], size: [0.61, 0.032, 0.52], rotation: rot });

        const cutPhase = (mx - CUT_L) / (CUT_R - CUT_L);
        if (cutPhase < 0.36) {
          subbase.push({ center: [mx, y - 0.006, z + 0.3], size: [0.61, 0.042, 0.52], rotation: rot });
          deckBlocks.push({ center: [mx, y - 0.085, z + 0.3], size: [0.61, 0.12, 0.58], rotation: rot });
          // Geogrid tensile reinforcement mesh inside stepped pavement sub-base cutaway
          rebar.push(...buildRebarCageMembers([mx, y - 0.022, z + 0.3], [0.56, 0.012, 0.48], 4, 1, 4, 0.009, rot));
        } else {
          xrays.push({ center: [mx, y - 0.07, z + 0.33], size: [0.61, 0.18, 0.64], rotation: rot });
          rebar.push(...buildRebarCageMembers([mx, y - 0.07, z + 0.33], [0.56, 0.13, 0.56], 3, 2, 4, 0.013, rot));
        }
      }
    }

    const fX = riverMidX - ARCH_HALF - 0.18;
    const fZ = roadZ(fX);
    const fY = terrainHeight(fX, fZ) + 0.08;

    return {
      archSegments: arches,
      archRibGeos: archSweptGeos,
      archTubeStruts: archStruts,
      spandrelCols: spandrels,
      spandrelShafts: spandrelCyls,
      bearingPads: bearings,
      concreteDeck: deckBlocks,
      precastGirders: girders,
      expansionJoints: joints,
      retainingWalls: walls,
      farPiles: farPileList,
      asphaltLanes: asphalt,
      subbaseLayers: subbase,
      laneMarks: marks,
      guardrails: rails,
      gantryAndLamps: gantries,
      rebarMembers: rebar,
      ptTendons: tendons,
      sensorNodes: sensors,
      envelopeBeacons: envBeacons,
      xrayBlocks: xrays,
      foundationCenter: [fX, fY, fZ] as Point,
      crestCallout: [riverMidX + 0.6, roadGrade(riverMidX + 0.6) + 0.16, roadZ(riverMidX + 0.6) - 0.64] as Point,
      archSpanStart: [riverMidX - ARCH_HALF, fY + 0.18, roadZ(riverMidX - ARCH_HALF) + 1.25] as Point,
      archSpanEnd: [riverMidX + ARCH_HALF, fY + 0.18, roadZ(riverMidX + ARCH_HALF) + 1.25] as Point,
    };
  }, [riverMidX, CUT_L, CUT_R]);

  useEffect(
    () => () => {
      archRibGeos.forEach((g) => g.dispose());
    },
    [archRibGeos],
  );

  return (
    <group>
      <group userData={{ bimTier: 0 }}>
        <CadBoxes items={retainingWalls} color={SCENE.footing} edgeOpacity={0.22} />
        <TaperedMembers items={farPiles} color={SCENE.concreteDark} roughness={0.82} radialSegments={16} />
        <BoredPileFoundation
          center={foundationCenter}
          capSize={[1.55, 0.42, 1.95]}
          pileCountX={2}
          pileCountZ={3}
          pileDepth={1.35}
          pileRadius={0.13}
        />
      </group>

      <group userData={{ bimTier: 1 }}>
        {archRibGeos.map((g, idx) => (
          <CadSolid key={idx} geometry={g} color={SCENE.concrete} edgeOpacity={0.24} thresholdAngle={28} />
        ))}
        <TaperedMembers items={archTubeStruts} color={SCENE.concreteLight} radialSegments={12} />
        <CadBoxes items={archSegments} color={SCENE.concrete} edgeOpacity={0.22} />
        <TaperedMembers items={spandrelShafts} color={SCENE.concreteLight} topScale={0.94} radialSegments={14} />
        <CadBoxes items={spandrelCols} color={SCENE.concreteLight} edgeOpacity={0.22} />
        <TaperedMembers items={bearingPads} color={SCENE.steel} textureKind="steel" metalness={0.8} roughness={0.28} radialSegments={14} />
      </group>

      <group userData={{ bimTier: 2 }}>
        {xrayBlocks.map((b, idx) => (
          <XRayBox key={idx} center={b.center} size={b.size} rotation={b.rotation} opacity={0.22} />
        ))}
        <TaperedMembers items={rebarMembers} color={SCENE.xrayRebar} metalness={0.35} roughness={0.34} radialSegments={6} castShadow={false} />
        <TaperedMembers items={ptTendons} color={SCENE.tealBright} metalness={0.45} roughness={0.28} radialSegments={8} castShadow={false} />
        {sensorNodes.map((pt, idx) => (
          <mesh key={idx} position={pt}>
            <sphereGeometry args={[0.05, 10, 10]} />
            <meshBasicMaterial color={SCENE.datumOrange} />
          </mesh>
        ))}
      </group>

      <group userData={{ bimTier: 3 }}>
        <CadBoxes items={precastGirders} color={SCENE.concreteLight} />
        <CadBoxes items={concreteDeck} color={SCENE.concrete} />
        <CadBoxes items={expansionJoints} color={SCENE.steel} textureKind="steel" metalness={0.76} roughness={0.32} />
        <CadBoxes items={subbaseLayers} color="#b8c4ce" />
        <CadBoxes items={asphaltLanes} color={SCENE.asphalt} textureKind="asphalt" roughness={0.9} edgeOpacity={0.38} />
      </group>

      <group userData={{ bimTier: 4 }}>
        <CadBoxes items={laneMarks} color={SCENE.laneMark} edges={false} castShadow={false} />
        <TaperedMembers items={guardrails} color={SCENE.hardware} metalness={0.72} roughness={0.34} textureKind="hardware" radialSegments={6} />
        <CadBoxes items={gantryAndLamps} color={SCENE.steel} textureKind="steel" metalness={0.76} roughness={0.32} />
        {envelopeBeacons.map((pt, idx) => (
          <mesh key={idx} position={pt}>
            <sphereGeometry args={[0.045, 10, 10]} />
            <meshBasicMaterial color={SCENE.datumOrange} />
          </mesh>
        ))}
      </group>

      <CadElevationCallout anchor={crestCallout} offset={[2.2, 0.95, 0]} label="EL +118.4m · +2.2%" />
      <CadSpanDimension start={archSpanStart} end={archSpanEnd} witnessOffset={[0, 0, 0.6]} label="ARCH SPAN 110m" />
    </group>
  );
}

/* ============================================================================
 * 3. HIGH-PRESSURE TWIN TRANSMISSION PIPELINE & SUSPENSION BRIDGE (system = 2)
 *    Twin DN-1800 transmission mains, 3D space-frame suspension pipe-bridge,
 *    sculpted A-frame portal towers, valve & metering station, X-Ray pipe
 *    casing + pressurized flow core cutaway, and X-Ray anchor foundation.
 * ============================================================================ */
const PIPE_CUT_L = -7.6;
const PIPE_CUT_R = -4.5;
const PIPE_TOWER_L = -3.9;
const PIPE_TOWER_R = 3.9;

export function pipeElevation(x: number) {
  const z = alignmentZ(x);
  const ty = terrainHeight(x, z);
  if (Math.abs(x) <= PIPE_TOWER_R) {
    const yL = terrainHeight(PIPE_TOWER_L, alignmentZ(PIPE_TOWER_L)) + 0.46;
    const yR = terrainHeight(PIPE_TOWER_R, alignmentZ(PIPE_TOWER_R)) + 0.46;
    const u = (x - PIPE_TOWER_L) / (PIPE_TOWER_R - PIPE_TOWER_L);
    return THREE.MathUtils.lerp(yL, yR, u) + Math.sin(u * Math.PI) * 0.08;
  }
  return ty + 0.46;
}

export function PipelineStructure() {

  const {
    mainPipeLeftGeo,
    mainPipeRightGeo,
    auxPipeGeo,
    xrayOuterPipeGeo,
    flowCoreGeo,
    footingPads,
    farPiles,
    concretePiers,
    saddleGeos,
    portalTowers,
    catwalkDeck,
    trussMembers,
    cables,
    flangeRings,
    internalBaffles,
    valvemanifold,
    orangeAccents,
    rebarMembers,
    rockAnchors,
    pipeSensors,
    foundationCenter,
    towerCallout,
    spanStart,
    spanEnd,
  } = useMemo(() => {
    const sampleCurve = (x0: number, x1: number, n: number, zOffset: number) =>
      Array.from({ length: n }, (_, i) => {
        const x = x0 + ((x1 - x0) * i) / (n - 1);
        return new THREE.Vector3(x, pipeElevation(x), alignmentZ(x) + zOffset);
      });

    const pLeft = new THREE.TubeGeometry(new THREE.CatmullRomCurve3(sampleCurve(-18, PIPE_CUT_L, 36, 0.22)), 44, 0.16, 16, false);
    const pRight = new THREE.TubeGeometry(new THREE.CatmullRomCurve3(sampleCurve(PIPE_CUT_R, 18, 84, 0.22)), 96, 0.16, 16, false);
    const pAux = new THREE.TubeGeometry(new THREE.CatmullRomCurve3(sampleCurve(-18, 18, 110, -0.22)), 120, 0.13, 14, false);
    const pXray = new THREE.TubeGeometry(new THREE.CatmullRomCurve3(sampleCurve(PIPE_CUT_L, PIPE_CUT_R, 18, 0.22)), 24, 0.165, 16, false);
    const pCore = new THREE.TubeGeometry(new THREE.CatmullRomCurve3(sampleCurve(PIPE_CUT_L - 0.05, PIPE_CUT_R + 0.05, 18, 0.22)), 24, 0.095, 12, false);

    const footings: Member[] = [];
    const farPileList: Member[] = [];
    const piers: Member[] = [];
    const sGeos: { geo: THREE.BufferGeometry; pos: Point; rot: Point }[] = [];
    const towers: Member[] = [];
    const catwalk: Member[] = [];
    const truss: Member[] = [];
    const cab: Member[] = [];
    const flanges: Member[] = [];
    const baffles: Member[] = [];
    const manifold: Member[] = [];
    const accents: Member[] = [];
    const rebar: Member[] = [];
    const anchors: Member[] = [];
    const pSensors: Point[] = [];

    // 1. Concrete Saddle Piers (Tier 1) & Spread Footings (Tier 0) + Bolted Ring Clamps (Tier 3)
    for (let x = -17; x <= 17; x += 1.4) {
      if (Math.abs(x) < PIPE_TOWER_R + 0.5) continue;
      const z = alignmentZ(x);
      const ty = terrainHeight(x, z);
      const py = pipeElevation(x);
      const yaw = -Math.atan(0.005 * x);
      const inCut = x > PIPE_CUT_L + 0.2 && x < PIPE_CUT_R - 0.2;
      if (!inCut) {
        const pierH = Math.max(0.28, py - ty);
        sGeos.push({
          geo: buildCurvedPipeSaddleGeometry(pierH, 0.34, -0.22, 0.135, 0.22, 0.165),
          pos: [x, py, z],
          rot: [0, yaw, 0],
        });
        footings.push(
          { center: [x, ty + 0.04, z], size: [0.58, 0.14, 1.16], rotation: [0, yaw, 0] },
          // Pipe-trench concrete bedding apron pad
          { center: [x, ty - 0.05, z], size: [0.74, 0.08, 1.32], rotation: [0, yaw, 0] }
        );
      }
      flanges.push(
        { center: [x, py, z - 0.22], size: [0.34, 0.05, 0.34], rotation: [0, yaw, Math.PI / 2] },
        ...(inCut ? [] : [{ center: [x, py, z + 0.22] as Point, size: [0.40, 0.05, 0.40] as Point, rotation: [0, yaw, Math.PI / 2] as Point }])
      );
    }

    // Internal steel baffle/stiffener rings, ultrasonic flow-meter transducers & helical casing rebar inside X-Ray pipe cutaway (-7.6 .. -4.5, Tier 2!)
    for (let x = PIPE_CUT_L + 0.32; x < PIPE_CUT_R - 0.18; x += 0.38) {
      const py = pipeElevation(x);
      const pz = alignmentZ(x) + 0.22;
      baffles.push({ center: [x, py, pz], size: [0.032, 0.31, 0.31] });
    }
    for (const sx of [PIPE_CUT_L + 0.75, (PIPE_CUT_L + PIPE_CUT_R) * 0.5, PIPE_CUT_R - 0.65]) {
      pSensors.push([sx, pipeElevation(sx) + 0.18, alignmentZ(sx) + 0.22]);
    }
    for (let b = 0; b < 6; b++) {
      const ang = (b / 6) * Math.PI * 2;
      const dy = Math.sin(ang) * 0.135;
      const dz = Math.cos(ang) * 0.135;
      rebar.push(
        beam(
          [PIPE_CUT_L + 0.08, pipeElevation(PIPE_CUT_L + 0.08) + dy, alignmentZ(PIPE_CUT_L + 0.08) + 0.22 + dz],
          [PIPE_CUT_R - 0.08, pipeElevation(PIPE_CUT_R - 0.08) + dy, alignmentZ(PIPE_CUT_R - 0.08) + 0.22 + dz],
          0.011
        )
      );
    }

    // 2. Twin Sculpted Concrete A-Frame Suspension Portal Towers (-3.9 and +3.9)
    for (const tx of [PIPE_TOWER_L, PIPE_TOWER_R]) {
      const tz = alignmentZ(tx);
      const ty = terrainHeight(tx, tz) - 0.1;
      const py = pipeElevation(tx);
      const apexY = py + 2.55;
      const isNear = tx < 0;

      if (!isNear) {
        footings.push(
          { center: [tx, ty + 0.15, tz], size: [1.35, 0.38, 1.9] },
          { center: [tx, ty - 0.08, tz], size: [1.65, 0.12, 2.2] }
        );
        for (const pxOff of [-0.38, 0.38]) {
          for (const pzOff of [-0.55, 0, 0.55]) {
            farPileList.push(
              { center: [tx + pxOff, ty - 0.62, tz + pzOff], size: [0.22, 1.15, 0.22] },
              { center: [tx + pxOff, ty - 1.22, tz + pzOff], size: [0.32, 0.12, 0.32] }
            );
          }
        }
      } else {
        rebar.push(...buildRebarCageMembers([tx, ty + 0.36, tz + 0.35], [0.95, 0.42, 0.75], 5, 3, 4, 0.015));
        for (const axOff of [-0.28, 0.28]) {
          anchors.push(beam([tx + axOff, ty + 0.58, tz + 0.42], [tx + axOff, ty - 0.95, tz + 0.42], 0.022));
        }
      }

      for (const side of [-1, 1]) {
        const legBotZ = tz + side * 0.74;
        const legMidZ = THREE.MathUtils.lerp(legBotZ, tz + side * 0.42, 0.48);
        const legTopZ = tz + side * 0.42;
        sGeos.push(
          {
            geo: buildChamferedPylonLegGeometry([
              { center: [tx, ty + 0.14, legBotZ], width: 0.4, depth: 0.4, chamfer: 0.09 },
              { center: [tx, ty + 0.36, THREE.MathUtils.lerp(legBotZ, legMidZ, 0.12)], width: 0.32, depth: 0.32, chamfer: 0.08 },
              { center: [tx, py + 1.18, legMidZ], width: 0.28, depth: 0.28, chamfer: 0.07 },
              { center: [tx, apexY, legTopZ], width: 0.24, depth: 0.24, chamfer: 0.06 },
            ]),
            pos: [0, 0, 0],
            rot: [0, 0, 0],
          },
          {
            geo: buildChamferedBlockGeometry(0.32, 0.14, 0.32, 0.07),
            pos: [tx, apexY + 0.07, legTopZ],
            rot: [0, 0, 0],
          },
        );
        // Steel top cable-saddle housing & lightning finial on every portal tower peak (Tier 4)
        manifold.push({ center: [tx, apexY + 0.18, tz + side * 0.42], size: [0.22, 0.12, 0.22] });
        truss.push(beam([tx, apexY + 0.24, tz + side * 0.42], [tx, apexY + 0.58, tz + side * 0.42], 0.014));
        accents.push({ center: [tx, apexY + 0.6, tz + side * 0.42], size: [0.06, 0.06, 0.06] });
      }
      // Vertical steel inspection ladder climbing near portal tower leg
      if (isNear) {
        truss.push(
          beam([tx - 0.16, ty + 0.32, tz + 0.68], [tx - 0.16, apexY - 0.1, tz + 0.42], 0.014),
          beam([tx - 0.16, ty + 0.32, tz + 0.58], [tx - 0.16, apexY - 0.1, tz + 0.32], 0.014)
        );
        for (let lr = 0; lr < 10; lr++) {
          const u = (lr + 0.5) / 10;
          const ly = THREE.MathUtils.lerp(ty + 0.35, apexY - 0.12, u);
          const lz = THREE.MathUtils.lerp(tz + 0.63, tz + 0.37, u);
          truss.push(beam([tx - 0.16, ly, lz - 0.05], [tx - 0.16, ly, lz + 0.05], 0.01));
        }
      }
      sGeos.push(
        {
          geo: buildHammerheadPierCapGeometry(1.36, 0.26, 0.16, 0.36),
          pos: [tx, py - 0.28, tz],
          rot: [0, 0, 0],
        },
        {
          geo: buildArchedPortalBeamGeometry(1.12, 0.22, 0.32, 0.22),
          pos: [tx, py + 1.18, tz],
          rot: [0, 0, 0],
        },
        {
          geo: buildArchedPortalBeamGeometry(0.96, 0.24, 0.34, 0.22),
          pos: [tx, apexY - 0.18, tz],
          rot: [0, 0, 0],
        },
      );
    }

    // 3. Suspended Maintenance Catwalk Deck (Tier 3) + 3D Warren Truss, Catenary Cables & Hangers (Tier 4)
    const spanSteps = 16;
    const apexYL = pipeElevation(PIPE_TOWER_L) + 2.58;
    const apexYR = pipeElevation(PIPE_TOWER_R) + 2.58;
    const catenaryY = (x: number) => {
      const u = (x - PIPE_TOWER_L) / (PIPE_TOWER_R - PIPE_TOWER_L);
      return THREE.MathUtils.lerp(apexYL, apexYR, u) - 1.52 * 4 * u * (1 - u);
    };

    for (let i = 0; i < spanSteps; i++) {
      const x1 = PIPE_TOWER_L + ((PIPE_TOWER_R - PIPE_TOWER_L) * i) / spanSteps;
      const x2 = PIPE_TOWER_L + ((PIPE_TOWER_R - PIPE_TOWER_L) * (i + 1)) / spanSteps;
      const mx = (x1 + x2) * 0.5;
      const z1 = alignmentZ(x1);
      const z2 = alignmentZ(x2);
      const y1 = pipeElevation(x1);
      const y2 = pipeElevation(x2);
      const cy1 = catenaryY(x1);
      const cy2 = catenaryY(x2);

      // Steel grating inspection catwalk + twin safety handrails + thermal expansion saddle clamps at hangers
      catwalk.push({
        center: [mx, (y1 + y2) * 0.5 + 0.22, (z1 + z2) * 0.5],
        size: [(PIPE_TOWER_R - PIPE_TOWER_L) / spanSteps - 0.03, 0.03, 0.26],
      });
      for (const hrSide of [-0.14, 0.14]) {
        truss.push(
          beam([x1, y1 + 0.23, z1 + hrSide], [x1, y1 + 0.42, z1 + hrSide], 0.011),
          beam([x1, y1 + 0.41, z1 + hrSide], [x2, y2 + 0.41, z2 + hrSide], 0.012)
        );
      }
      if (i > 0 && i % 2 === 0) {
        flanges.push(
          { center: [x1, y1, z1 - 0.22], size: [0.06, 0.31, 0.31] },
          { center: [x1, y1, z1 + 0.22], size: [0.06, 0.37, 0.37] }
        );
      }

      for (const side of [-0.46, 0.46]) {
        truss.push(
          beam([x1, y1 - 0.24, z1 + side], [x2, y2 - 0.24, z2 + side], 0.032),
          beam([x1, y1 + 0.28, z1 + side], [x2, y2 + 0.28, z2 + side], 0.032),
          beam(
            [x1, i % 2 === 0 ? y1 - 0.24 : y1 + 0.28, z1 + side],
            [x2, i % 2 === 0 ? y2 + 0.28 : y2 - 0.24, z2 + side],
            0.022
          )
        );
        const sNorm = Math.sign(side);
        const cz1 = z1 + sNorm * THREE.MathUtils.lerp(0.42, 0.46, Math.sin((i / spanSteps) * Math.PI));
        const cz2 = z2 + sNorm * THREE.MathUtils.lerp(0.42, 0.46, Math.sin(((i + 1) / spanSteps) * Math.PI));
        cab.push(beam([x1, cy1, cz1], [x2, cy2, cz2], 0.024));
        if (i > 0) {
          cab.push(beam([x1, y1 + 0.28, z1 + side], [x1, cy1, cz1], 0.014));
        }
      }
      truss.push(
        beam([x1, y1 - 0.24, z1 - 0.46], [x1, y1 - 0.24, z1 + 0.46], 0.028),
        beam([x1, y1 + 0.28, z1 - 0.46], [x1, y1 + 0.28, z1 + 0.46], 0.022)
      );
    }

    // Backstay anchor cables, ribbed gravity anchor blocks & lateral aerodynamic wind-guy cables
    for (const dir of [-1, 1]) {
      const tx = dir < 0 ? PIPE_TOWER_L : PIPE_TOWER_R;
      const ax = tx + dir * 2.85;
      const tz = alignmentZ(tx);
      const az = alignmentZ(ax);
      const apexY = pipeElevation(tx) + 2.58;
      const anchorY = terrainHeight(ax, az) + 0.16;
      footings.push(
        { center: [ax, anchorY, az], size: [0.88, 0.48, 1.46] },
        { center: [ax + dir * 0.28, anchorY - 0.12, az], size: [0.46, 0.26, 1.62] }
      );
      for (const side of [-1, 1]) {
        cab.push(beam([tx, apexY, tz + side * 0.42], [ax, anchorY + 0.14, az + side * 0.45], 0.024));
        manifold.push({ center: [ax - dir * 0.16, anchorY + 0.18, az + side * 0.45], size: [0.16, 0.12, 0.14] });
      }
    }
    // Iconic lateral wind-guy cables stabilizing mid-span pipe-bridge against crosswinds
    for (const wSide of [-1, 1]) {
      const waZ = alignmentZ(0) + wSide * 3.6;
      const waY = terrainHeight(0, waZ) + 0.12;
      footings.push({ center: [0, waY, waZ], size: [0.68, 0.34, 0.68] });
      for (const wx of [-2.0, 0, 2.0]) {
        cab.push(beam([wx, pipeElevation(wx) - 0.14, alignmentZ(wx) + wSide * 0.46], [0, waY + 0.1, waZ], 0.015));
      }
    }

    // 4. Valve, Pigging, Blowdown Vent & SCADA Metering Manifold Station at x = -9.6
    const vx = -9.6;
    const vz = alignmentZ(vx);
    const vty = terrainHeight(vx, vz);
    const vpy = pipeElevation(vx);
    footings.push(
      { center: [vx, vty + 0.08, vz], size: [2.35, 0.24, 2.1] },
      { center: [vx, vty - 0.06, vz], size: [2.55, 0.1, 2.3] }
    );
    for (const pzOff of [-0.22, 0.22]) {
      manifold.push(
        { center: [vx - 0.45, vpy + 0.18, vz + pzOff], size: [0.34, 0.42, 0.34] },
        { center: [vx + 0.45, vpy + 0.18, vz + pzOff], size: [0.34, 0.42, 0.34] },
        beam([vx - 0.45, vpy + 0.42, vz + pzOff], [vx + 0.45, vpy + 0.42, vz + pzOff], 0.07)
      );
      accents.push(
        { center: [vx - 0.45, vpy + 0.54, vz + pzOff], size: [0.24, 0.04, 0.24] },
        { center: [vx + 0.45, vpy + 0.54, vz + pzOff], size: [0.24, 0.04, 0.24] }
      );
    }
    // Horizontal pig-launcher barrel, vertical pressure-relief vent stack & SCADA telemetry mast
    manifold.push(
      { center: [vx, vpy + 0.48, vz + 0.68], size: [0.36, 0.92, 0.36] },
      { center: [vx - 0.12, vpy + 0.14, vz - 0.68], size: [1.15, 0.28, 0.28] },
      { center: [vx - 0.72, vpy + 0.14, vz - 0.68], size: [0.1, 0.38, 0.38] }
    );
    truss.push(
      beam([vx + 0.65, vpy + 0.16, vz - 0.68], [vx + 0.65, vpy + 1.38, vz - 0.68], 0.045),
      beam([vx + 0.72, vpy + 0.2, vz + 0.72], [vx + 0.72, vpy + 1.65, vz + 0.72], 0.022),
      beam([vx + 0.56, vpy + 1.48, vz + 0.72], [vx + 0.88, vpy + 1.48, vz + 0.72], 0.016)
    );
    accents.push(
      { center: [vx, vpy + 0.98, vz + 0.68], size: [0.16, 0.1, 0.16] },
      { center: [vx + 0.72, vpy + 1.68, vz + 0.72], size: [0.07, 0.07, 0.07] },
      { center: [vx - 0.76, vpy + 0.14, vz - 0.68], size: [0.06, 0.22, 0.22] }
    );

    const nearTz = alignmentZ(PIPE_TOWER_L);
    const nearTy = terrainHeight(PIPE_TOWER_L, nearTz) + 0.08;
    const farTz = alignmentZ(PIPE_TOWER_R);
    const farTy = terrainHeight(PIPE_TOWER_R, farTz) + 0.04;

    return {
      mainPipeLeftGeo: pLeft,
      mainPipeRightGeo: pRight,
      auxPipeGeo: pAux,
      xrayOuterPipeGeo: pXray,
      flowCoreGeo: pCore,
      footingPads: footings,
      farPiles: farPileList,
      concretePiers: piers,
      saddleGeos: sGeos,
      portalTowers: towers,
      catwalkDeck: catwalk,
      trussMembers: truss,
      cables: cab,
      flangeRings: flanges,
      internalBaffles: baffles,
      valvemanifold: manifold,
      orangeAccents: accents,
      rebarMembers: rebar,
      rockAnchors: anchors,
      pipeSensors: pSensors,
      foundationCenter: [PIPE_TOWER_L, nearTy, nearTz] as Point,
      towerCallout: [PIPE_TOWER_L, pipeElevation(PIPE_TOWER_L) + 2.66, nearTz + 0.42] as Point,
      spanStart: [PIPE_TOWER_L, nearTy + 0.4, nearTz + 1.15] as Point,
      spanEnd: [PIPE_TOWER_R, farTy + 0.4, farTz + 1.15] as Point,
    };
  }, []);

  useEffect(
    () => () => {
      mainPipeLeftGeo.dispose();
      mainPipeRightGeo.dispose();
      auxPipeGeo.dispose();
      xrayOuterPipeGeo.dispose();
      flowCoreGeo.dispose();
      saddleGeos.forEach((item) => item.geo.dispose());
    },
    [mainPipeLeftGeo, mainPipeRightGeo, auxPipeGeo, xrayOuterPipeGeo, flowCoreGeo, saddleGeos]
  );

  return (
    <group>
      {/* Tier 0: Subsurface Excavated X-Ray Portal Tower Foundation, Far Piles & Saddle Footings */}
      <group userData={{ bimTier: 0 }}>
        <CadBoxes items={footingPads} color={SCENE.footing} />
        <TaperedMembers items={farPiles} color={SCENE.concreteDark} roughness={0.84} radialSegments={12} edges />
        <XRayBox
          center={[foundationCenter[0], foundationCenter[1] + 0.36, foundationCenter[2] + 0.35]}
          size={[1.05, 0.48, 0.82]}
          opacity={0.22}
        />
        <BoredPileFoundation
          center={foundationCenter}
          capSize={[1.45, 0.4, 1.95]}
          pileCountX={2}
          pileCountZ={3}
          pileDepth={1.3}
          pileRadius={0.13}
        />
      </group>

      {/* Tier 1: Curved Twin Y-Cradle Concrete Saddle Piers & A-Frame Suspension Portal Towers */}
      <group userData={{ bimTier: 1 }}>
        {saddleGeos.map((item, idx) => (
          <CadSolid key={idx} geometry={item.geo} color={SCENE.concrete} position={item.pos} rotation={item.rot} edgeOpacity={0.22} thresholdAngle={26} />
        ))}
        <CadBoxes items={concretePiers} color={SCENE.concrete} edgeOpacity={0.22} />
        <CadBoxes items={portalTowers} color={SCENE.concreteLight} edgeOpacity={0.22} />
      </group>

      {/* Tier 2: Surgical X-Ray Pipe Casing Cutaway, Internal Ring Stiffeners, Flow Core & Rock Anchors */}
      <group userData={{ bimTier: 2 }}>
        <XRayVolume geometry={xrayOuterPipeGeo} opacity={0.22} wireOpacity={0.85} />
        <CadBoxes items={internalBaffles} color={SCENE.steel} textureKind="steel" metalness={0.76} roughness={0.32} />
        <mesh geometry={flowCoreGeo}>
          <meshStandardMaterial color={SCENE.tealBright} roughness={0.22} metalness={0.25} transparent opacity={0.72} />
        </mesh>
        <TaperedMembers items={rebarMembers} color={SCENE.xrayRebar} metalness={0.35} roughness={0.34} radialSegments={6} castShadow={false} />
        <TaperedMembers items={rockAnchors} color={SCENE.tealBright} metalness={0.45} roughness={0.28} radialSegments={8} castShadow={false} />
        {pipeSensors.map((pt, idx) => (
          <mesh key={idx} position={pt}>
            <sphereGeometry args={[0.046, 10, 10]} />
            <meshBasicMaterial color={SCENE.datumOrange} />
          </mesh>
        ))}
      </group>

      {/* Tier 3: Twin High-Pressure Steel Transmission Mains, Flange Saddles & Suspended Catwalk Deck */}
      <group userData={{ bimTier: 3 }}>
        <CadSolid geometry={mainPipeLeftGeo} color={SCENE.steel} textureKind="steel" metalness={0.72} roughness={0.34} thresholdAngle={26} />
        <CadSolid geometry={mainPipeRightGeo} color={SCENE.steel} textureKind="steel" metalness={0.72} roughness={0.34} thresholdAngle={26} />
        <CadSolid geometry={auxPipeGeo} color={SCENE.hardware} textureKind="steel" metalness={0.68} roughness={0.38} thresholdAngle={26} />
        <TaperedMembers items={flangeRings} color={SCENE.steel} textureKind="steel" metalness={0.78} roughness={0.28} radialSegments={18} />
        <CadBoxes items={catwalkDeck} color={SCENE.concreteLight} edgeOpacity={0.24} />
      </group>

      {/* Tier 4: Outer Envelope — Space-Frame Warren Truss, Catenary Suspension & Valve Station */}
      <group userData={{ bimTier: 4 }}>
        <CadBoxes items={valvemanifold} color={SCENE.hardware} textureKind="hardware" metalness={0.74} roughness={0.32} edgeOpacity={0.26} />
        <TaperedMembers items={orangeAccents} color={SCENE.datumOrange} metalness={0.3} roughness={0.4} radialSegments={14} />
        <TaperedMembers items={trussMembers} color={SCENE.steel} metalness={0.78} roughness={0.3} textureKind="steel" radialSegments={8} />
        <TaperedMembers items={cables} color={SCENE.cable} metalness={0.82} roughness={0.24} textureKind="steel" radialSegments={8} />
      </group>

      <CadElevationCallout anchor={towerCallout} offset={[2.2, 0.05, 0]} label="EL +126.8m" />
      <CadSpanDimension start={spanStart} end={spanEnd} witnessOffset={[0, 0, 0.75]} label="SPAN 165m · DN 1800" />
    </group>
  );
}

/* ============================================================================
 * 4. DOUBLE-CURVATURE ARCH-GRAVITY DAM & GATED SPILLWAY (system = 3)
 *    Curved arch-gravity monoliths with CAD contraction joints, 4 Tainter
 *    spillway bays + ogee chute + baffled stilling basin, and surgical BIM
 *    X-Ray monolith cutaway revealing internal galleries, penstock conduit,
 *    3D rebar grid, and deep foundation grout curtain.
 * ============================================================================ */
function buildDamSegmentGeometry(xStart: number, xEnd: number, segsX: number) {
  // Upstream face nearly vertical (+Z facing reservoir); downstream face battered (-Z toward river tailrace).
  const profile: [number, number][] = [
    [0.28, 0.0],
    [0.24, 2.55],
    [-0.26, 2.55],
    [-0.58, 1.65],
    [-1.18, 0.72],
    [-1.82, 0.0],
    [0.28, 0.0],
  ];
  return buildSweptProfileGeometry(
    profile,
    xStart,
    xEnd,
    segsX,
    () => 0,
    (x) => damCurveZ(x)
  );
}

/** Slim beveled spillway guide fin pier hugging the exact downstream ogee chute curve. */
function buildSpillwayGuidePierGeometry(thickness = 0.16): THREE.BufferGeometry {
  const shape = new THREE.Shape();
  shape.moveTo(0.32, 0.08);
  shape.lineTo(0.32, 2.74);
  shape.quadraticCurveTo(0.26, 2.86, 0.14, 2.86);
  shape.lineTo(-0.56, 2.86);
  shape.lineTo(-0.82, 2.48);
  const steps = 16;
  for (let i = 0; i <= steps; i++) {
    const t = i / steps;
    const zDown = -0.82 - t * 1.84;
    const yTop = 2.18 * Math.pow(1 - (0.24 + t * 0.76), 1.38) + 0.16 * Math.sin((0.24 + t * 0.76) * Math.PI) + 0.28;
    shape.lineTo(zDown, Math.max(0.26, yTop));
  }
  shape.lineTo(-2.68, 0.08);
  shape.closePath();

  const geo = new THREE.ExtrudeGeometry(shape, {
    depth: thickness,
    bevelEnabled: true,
    bevelSize: 0.015,
    bevelThickness: 0.015,
    bevelSegments: 2,
    curveSegments: 12,
  });
  // rotateY(-PI/2) maps (x, y, z) -> (-z, y, +x), keeping +0.32 upstream and -2.68 downstream.
  geo.rotateY(-Math.PI / 2);
  geo.translate(thickness * 0.5, 0, 0);
  geo.computeVertexNormals();
  return geo;
}

function buildOgeeSpillwayGeometry() {
  const profile = new THREE.Shape();
  profile.moveTo(0.26, 0.08);
  profile.lineTo(0.22, 2.18);
  profile.lineTo(-0.22, 2.18);
  const steps = 24;
  for (let i = 1; i <= steps; i++) {
    const t = i / steps;
    const zDown = -0.22 - t * 2.45;
    const yOut = 2.18 * Math.pow(1 - t, 1.38) + 0.16 * Math.sin(t * Math.PI);
    profile.lineTo(zDown, Math.max(0.08, yOut));
  }
  profile.lineTo(-2.72, 0.08);
  profile.closePath();

  const geo = new THREE.ExtrudeGeometry(profile, { depth: 3.44, bevelEnabled: false, curveSegments: 16 });
  // rotateY(-PI/2) maps negative zDown downstream (-Z) toward the stilling basin instead of into the reservoir.
  geo.rotateY(-Math.PI / 2);
  geo.translate(1.72, 0, damCurveZ(0));
  geo.computeVertexNormals();
  return geo;
}

const DAM_CUT_L = -5.6;
const DAM_CUT_R = -2.3;

export function DamStructure() {
  const damLeftGeo = useMemo(() => buildDamSegmentGeometry(-8.5, DAM_CUT_L, 12), []);
  // Split around the open gated spillway bays (-1.72 .. +1.72) so the curved ogee chute & Tainter gates stay unobstructed.
  const damMidGeo = useMemo(() => buildDamSegmentGeometry(DAM_CUT_R, -1.72, 4), []);
  const damRightGeo = useMemo(() => buildDamSegmentGeometry(1.72, 8.5, 22), []);
  const damXrayGeo = useMemo(() => buildDamSegmentGeometry(DAM_CUT_L, DAM_CUT_R, 10), []);
  const ogeeGeo = useMemo(() => buildOgeeSpillwayGeometry(), []);
  const penstockGeo = useMemo(() => {
    const xMid = (DAM_CUT_L + DAM_CUT_R) * 0.5;
    const z0 = damCurveZ(xMid);
    const pts = [
      new THREE.Vector3(xMid, 1.72, z0 + 0.34),
      new THREE.Vector3(xMid, 1.48, z0 - 0.15),
      new THREE.Vector3(xMid, 0.88, z0 - 0.92),
      new THREE.Vector3(xMid, 0.34, z0 - 1.85),
      new THREE.Vector3(xMid, 0.26, z0 - 2.65),
    ];
    return new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts), 28, 0.17, 16, false);
  }, []);
  const bullnosePierGeo = useMemo(() => buildSpillwayGuidePierGeometry(0.16), []);
  const powerhouseGeo = useMemo(() => buildCurvedPowerhouseGeometry(1.86, 0.72, 1.18), []);
  const powerhousePos = useMemo<Point>(() => {
    const xMid = (DAM_CUT_L + DAM_CUT_R) * 0.5;
    return [xMid, 0.08, damCurveZ(xMid) - 2.72];
  }, []);

  useEffect(
    () => () => {
      damLeftGeo.dispose();
      damMidGeo.dispose();
      damRightGeo.dispose();
      damXrayGeo.dispose();
      ogeeGeo.dispose();
      penstockGeo.dispose();
      bullnosePierGeo.dispose();
      powerhouseGeo.dispose();
    },
    [damLeftGeo, damMidGeo, damRightGeo, damXrayGeo, ogeeGeo, penstockGeo, bullnosePierGeo, powerhouseGeo]
  );

  const {
    spillwayPiers,
    bullnosePierPositions,
    crestBlocks,
    crestAsphalt,
    trainingWalls,
    stillingBasin,
    powerhouseBlocks,
    gateArms,
    monolithJointsGeo,
    galleries,
    penstockRings,
    rebarMembers,
    anchorHeads,
    groutCurtainShafts,
    damBeacons,
    foundationCenter,
    hwlCallout,
    crestStart,
    crestEnd,
  } = useMemo(() => {
    const piers: Member[] = [];
    const crest: Member[] = [];
    const asphalt: Member[] = [];
    const tWalls: Member[] = [];
    const basin: Member[] = [];
    const powerhouse: Member[] = [];
    const arms: Member[] = [];
    const gal: Member[] = [];
    const pRings: Member[] = [];
    const rebar: Member[] = [];
    const heads: Point[] = [];
    const grout: Member[] = [];
    const dBeacons: Point[] = [];

    // 5 Sleek Profile-Matched Curved Spillway Guide Fin Piers (hugging ogee chute curve!)
    const pierGeos: { geo: THREE.BufferGeometry; pos: Point }[] = [];
    for (const px of [-1.72, -0.86, 0, 0.86, 1.72]) {
      const pz = damCurveZ(px);
      pierGeos.push({ geo: bullnosePierGeo, pos: [px, 0, pz] });
      // Subtle trunnion seat pad flush within pier flank (no oversized box ears!)
      piers.push({ center: [px, 1.96, pz - 0.58], size: [0.22, 0.16, 0.18] });
    }
    // Upstream trash-rack intake tower bays protruding into the reservoir ahead of the penstock
    const xMidIntake = (DAM_CUT_L + DAM_CUT_R) * 0.5;
    const zIntake = damCurveZ(xMidIntake);
    piers.push(
      { center: [xMidIntake - 0.34, 1.38, zIntake + 0.52], size: [0.18, 2.25, 0.48] },
      { center: [xMidIntake + 0.34, 1.38, zIntake + 0.52], size: [0.18, 2.25, 0.48] },
      { center: [xMidIntake, 2.54, zIntake + 0.52], size: [0.92, 0.16, 0.54] }
    );
    // Spillway control-room cantilevered balconies on outer piers (Tier 3)
    for (const cx of [-1.72, 1.72]) {
      const cz = damCurveZ(cx);
      crest.push({ center: [cx + Math.sign(cx) * 0.26, 2.74, cz - 0.58], size: [0.42, 0.1, 0.54] });
    }

    // Spillway chute flanking training walls (Tier 3 Decks & Chutes)
    for (const sx of [-1.74, 1.74]) {
      tWalls.push(
        beam([sx, 1.85, damCurveZ(sx) - 0.6], [sx, 0.36, damCurveZ(sx) - 2.68], 0.16, 0.38)
      );
    }

    // Radial Tainter Gate Hoist Gantry Bridges, Crane Rails, Hydraulic Cylinders & Trunnion Struts across the 4 Bays
    arms.push(
      { center: [0, 3.04, damCurveZ(0) - 0.2], size: [3.75, 0.08, 0.42] },
      { center: [0, 3.24, damCurveZ(0) - 0.2], size: [3.8, 0.06, 0.12] }
    );
    dBeacons.push([-1.72, 3.36, damCurveZ(-1.72) - 0.2], [1.72, 3.36, damCurveZ(1.72) - 0.2]);
    for (const bx of [-1.29, -0.43, 0.43, 1.29]) {
      const bz = damCurveZ(bx);
      arms.push(
        { center: [bx, 2.94, bz - 0.2], size: [0.64, 0.1, 0.32] },
        { center: [bx, 3.14, bz - 0.2], size: [0.32, 0.14, 0.26] },
        // Twin hydraulic hoist cylinders & horizontal Tainter gate stiffener ribs
        { center: [bx - 0.22, 2.66, bz - 0.14], size: [0.055, 0.64, 0.055] },
        { center: [bx + 0.22, 2.66, bz - 0.14], size: [0.055, 0.64, 0.055] },
        { center: [bx, 2.28, bz - 0.48], size: [0.62, 0.045, 0.06] },
        { center: [bx, 2.04, bz - 0.48], size: [0.62, 0.045, 0.06] },
        beam([bx - 0.26, 2.12, bz - 0.12], [bx - 0.26, 1.82, bz - 0.78], 0.045),
        beam([bx + 0.26, 2.12, bz - 0.12], [bx + 0.26, 1.82, bz - 0.78], 0.045)
      );
    }

    // Cantilevered Crest Roadway, Corbel Brackets, Parapet Light Poles & Asphalt Strip
    const crestPanelCount = 25;
    const crestPanelLength = 17 / crestPanelCount;
    for (let panel = 0; panel < crestPanelCount; panel++) {
      const x = -8.5 + panel * crestPanelLength;
      const mx = x + crestPanelLength / 2;
      if (mx > DAM_CUT_L + 0.2 && mx < DAM_CUT_R - 0.2) continue;
      const z1 = damCurveZ(x);
      const z2 = damCurveZ(x + crestPanelLength);
      const mz = (z1 + z2) * 0.5;
      const yaw = Math.atan2(z2 - z1, crestPanelLength);
      crest.push(
        { center: [mx, 2.6, mz], size: [0.7, 0.12, 0.66], rotation: [0, -yaw, 0] },
        { center: [mx, 2.71, mz + 0.29], size: [0.7, 0.12, 0.07], rotation: [0, -yaw, 0] },
        { center: [mx, 2.71, mz - 0.29], size: [0.7, 0.12, 0.07], rotation: [0, -yaw, 0] },
        // Downstream cantilevered corbel support bracket
        { center: [mx, 2.46, mz - 0.34], size: [0.12, 0.18, 0.2], rotation: [0, -yaw, 0] }
      );
      asphalt.push({ center: [mx, 2.67, mz], size: [0.7, 0.025, 0.46], rotation: [0, -yaw, 0] });
      if (panel % 3 === 0 && Math.abs(mx) > 1.9) {
        arms.push(
          { center: [mx, 2.98, mz - 0.29], size: [0.025, 0.44, 0.025] },
          { center: [mx, 3.2, mz - 0.2], size: [0.04, 0.025, 0.18] }
        );
      }
    }

    // Downstream Baffled Stilling Basin, Dentated End-Sill Teeth, Abutment Shear Keys & Energy-Dissipating Chute Blocks
    const toeZ = damCurveZ(0) - 2.68;
    basin.push(
      { center: [0, 0.08, toeZ - 0.55], size: [3.9, 0.16, 1.5] },
      { center: [-1.88, 0.34, toeZ - 0.5], size: [0.18, 0.56, 1.6] },
      { center: [1.88, 0.34, toeZ - 0.5], size: [0.18, 0.56, 1.6] },
      { center: [0, 0.22, toeZ - 1.22], size: [3.7, 0.24, 0.16] },
      { center: [-7.4, 0.16, damCurveZ(-7.4) - 0.7], size: [1.9, 0.36, 2.1] },
      { center: [7.4, 0.16, damCurveZ(7.4) - 0.7], size: [1.9, 0.36, 2.1] }
    );
    for (const bx of [-1.2, -0.6, 0, 0.6, 1.2]) {
      basin.push(
        { center: [bx, 0.22, toeZ - 0.35], size: [0.22, 0.22, 0.28] },
        { center: [bx, 0.2, toeZ - 0.85], size: [0.2, 0.18, 0.22] },
        { center: [bx + 0.28, 0.3, toeZ - 1.22], size: [0.16, 0.14, 0.16] }
      );
    }

    // Downstream Hydroelectric Powerhouse (clean barrel roof!) + Ground Switchyard Pad & Transformers
    const xMid = (DAM_CUT_L + DAM_CUT_R) * 0.5;
    const phZ = damCurveZ(xMid) - 2.72;
    powerhouse.push(
      // Clean concrete equipment plinth & switchyard deck beside powerhouse
      { center: [xMid, 0.14, phZ - 0.74], size: [1.56, 0.14, 0.52] },
      { center: [xMid - 0.4, 0.36, phZ - 0.74], size: [0.34, 0.32, 0.3] },
      { center: [xMid + 0.4, 0.36, phZ - 0.74], size: [0.34, 0.32, 0.3] },
    );
    // Tailrace discharge channel concrete guide walls (Tier 3)
    tWalls.push(
      { center: [xMid - 0.78, 0.24, phZ - 1.02], size: [0.16, 0.36, 0.86] },
      { center: [xMid + 0.78, 0.24, phZ - 1.02], size: [0.16, 0.36, 0.86] }
    );
    // Dark recessed turbine tailrace bays & switchyard portal gantry (Tier 4)
    for (const txOff of [-0.52, -0.34, 0.34, 0.52]) {
      arms.push({ center: [xMid + txOff, 0.64, phZ - 0.74], size: [0.032, 0.24, 0.032] });
    }
    for (const bayOff of [-0.52, 0, 0.52]) {
      arms.push({ center: [xMid + bayOff, 0.3, phZ - 0.6], size: [0.34, 0.38, 0.04] });
    }
    arms.push(
      { center: [xMid - 0.72, 0.96, phZ - 0.76], size: [0.06, 1.56, 0.06] },
      { center: [xMid + 0.72, 0.96, phZ - 0.76], size: [0.06, 1.56, 0.06] },
      { center: [xMid, 1.72, phZ - 0.76], size: [1.54, 0.07, 0.07] },
      beam([xMid - 0.4, 0.74, phZ - 0.74], [xMid - 0.4, 1.7, phZ - 0.76], 0.012),
      beam([xMid + 0.4, 0.74, phZ - 0.74], [xMid + 0.4, 1.7, phZ - 0.76], 0.012),
    );
    // Francis turbine spiral scroll-case & draft-tube elbow housing at base of X-Ray penstock (Tier 2)
    pRings.push(
      { center: [xMid, 0.28, phZ + 0.26], size: [0.62, 0.42, 0.62] },
      { center: [xMid, 0.18, phZ - 0.24], size: [0.46, 0.24, 0.56] }
    );

    // Internal Inspection & Drainage Galleries + Vertical Elevator Shaft + Penstock Stiffener Rings
    const galRot: Point = [0, -Math.atan2(damCurveZ(DAM_CUT_R) - damCurveZ(DAM_CUT_L), DAM_CUT_R - DAM_CUT_L), 0];
    for (const [gy, gzOff] of [
      [1.82, -0.05],
      [0.64, -0.32],
    ]) {
      gal.push({
        center: [xMid, gy, damCurveZ(xMid) + gzOff],
        size: [DAM_CUT_R - DAM_CUT_L - 0.16, 0.32, 0.24],
        rotation: galRot,
      });
    }
    gal.push({ center: [xMid + 0.85, 1.24, damCurveZ(xMid + 0.85) - 0.16], size: [0.26, 1.48, 0.24] });
    for (const [py, pzOff] of [
      [1.56, -0.02],
      [1.12, -0.58],
      [0.62, -1.35],
    ]) {
      pRings.push({ center: [xMid, py, damCurveZ(xMid) + pzOff], size: [0.42, 0.08, 0.42], rotation: [0.65, 0, 0] });
    }

    // Upstream & downstream face reinforcement mats + vertical PT anchor tendons
    for (let ix = 0; ix <= 7; ix++) {
      const rx = THREE.MathUtils.lerp(DAM_CUT_L + 0.18, DAM_CUT_R - 0.18, ix / 7);
      const rz = damCurveZ(rx);
      rebar.push(
        beam([rx, 0.08, rz + 0.2], [rx, 2.48, rz + 0.18], 0.016),
        beam([rx, 0.08, rz - 1.65], [rx, 1.58, rz - 0.52], 0.016),
        beam([rx, 1.58, rz - 0.52], [rx, 2.48, rz - 0.2], 0.016),
        beam([rx, 2.48, rz + 0.04], [rx, -1.35, rz + 0.04], 0.024)
      );
      heads.push([rx, 2.5, rz + 0.04]);
      grout.push({ center: [rx, -0.72, rz + 0.04], size: [0.11, 1.38, 0.11] });
    }
    for (const hy of [0.35, 0.72, 1.1, 1.48, 1.88, 2.32]) {
      const zOff = hy > 1.6 ? -0.18 : -0.35 - (1.6 - hy) * 0.72;
      rebar.push(
        beam([DAM_CUT_L + 0.15, hy, damCurveZ(DAM_CUT_L + 0.15) + 0.19], [DAM_CUT_R - 0.15, hy, damCurveZ(DAM_CUT_R - 0.15) + 0.19], 0.014),
        beam([DAM_CUT_L + 0.15, hy, damCurveZ(DAM_CUT_L + 0.15) + zOff], [DAM_CUT_R - 0.15, hy, damCurveZ(DAM_CUT_R - 0.15) + zOff], 0.014)
      );
    }

    const jointPts: number[] = [];
    for (let jx = -7.5; jx <= 7.5; jx += 1.25) {
      if (jx > DAM_CUT_L && jx < DAM_CUT_R) continue;
      if (Math.abs(jx) < 1.8) continue;
      const jz = damCurveZ(jx);
      jointPts.push(
        jx, 0.05, jz + 0.28, jx, 2.55, jz + 0.25,
        jx, 2.55, jz - 0.26, jx, 1.65, jz - 0.59,
        jx, 1.65, jz - 0.59, jx, 0.72, jz - 1.19,
        jx, 0.72, jz - 1.19, jx, 0.05, jz - 1.83
      );
    }
    const jointsGeo = new THREE.BufferGeometry();
    jointsGeo.setAttribute("position", new THREE.Float32BufferAttribute(jointPts, 3));

    return {
      spillwayPiers: piers,
      bullnosePierPositions: pierGeos,
      crestBlocks: crest,
      crestAsphalt: asphalt,
      trainingWalls: tWalls,
      stillingBasin: basin,
      powerhouseBlocks: powerhouse,
      gateArms: arms,
      monolithJointsGeo: jointsGeo,
      galleries: gal,
      penstockRings: pRings,
      rebarMembers: rebar,
      anchorHeads: heads,
      groutCurtainShafts: grout,
      damBeacons: dBeacons,
      foundationCenter: [xMid, 0.12, damCurveZ(xMid) - 0.85] as Point,
      hwlCallout: [-0.8, 3.24, damCurveZ(-0.8) - 0.2] as Point,
      crestStart: [-6.8, 0.22, damCurveZ(-6.8) - 4.25] as Point,
      crestEnd: [6.4, 0.22, damCurveZ(6.4) - 4.25] as Point,
    };
  }, [bullnosePierGeo]);

  useEffect(() => () => monolithJointsGeo.dispose(), [monolithJointsGeo]);

  return (
    <group>
      {/* Tier 0: Subsurface Foundation Socket, Bedrock Grout Curtain, Abutment Keys & Stilling Basin */}
      <group userData={{ bimTier: 0 }}>
        <CadBoxes items={stillingBasin} color={SCENE.footing} />
        <TaperedMembers items={groutCurtainShafts} color={SCENE.xrayShell} metalness={0.15} roughness={0.35} radialSegments={10} />
        <BoredPileFoundation
          center={foundationCenter}
          capSize={[2.4, 0.4, 1.9]}
          pileCountX={3}
          pileCountZ={2}
          pileDepth={1.35}
          pileRadius={0.13}
          rotationY={Math.PI}
        />
      </group>

      {/* Tier 1: Primary Arch-Gravity Concrete Monoliths & Profile-Matched Spillway Guide Piers */}
      <group userData={{ bimTier: 1 }}>
        <CadSolid geometry={damLeftGeo} color={SCENE.concrete} thresholdAngle={24} edgeOpacity={0.26} />
        <CadSolid geometry={damMidGeo} color={SCENE.concrete} thresholdAngle={24} edgeOpacity={0.26} />
        <CadSolid geometry={damRightGeo} color={SCENE.concrete} thresholdAngle={24} edgeOpacity={0.26} />
        <lineSegments geometry={monolithJointsGeo}>
          <lineBasicMaterial color={SCENE.cadLine} transparent opacity={0.32} />
        </lineSegments>
        {bullnosePierPositions.map((item, idx) => (
          <CadSolid key={idx} geometry={bullnosePierGeo} color={SCENE.concreteLight} position={item.pos} thresholdAngle={28} edgeOpacity={0.26} />
        ))}
        <CadBoxes items={spillwayPiers} color={SCENE.concreteLight} edgeOpacity={0.26} />
      </group>

      {/* Tier 2: Surgical BIM X-Ray Monolith Cutaway, Galleries, Elevator Shaft, Penstock & Rock Anchors */}
      <group userData={{ bimTier: 2 }}>
        <XRayVolume geometry={damXrayGeo} opacity={0.22} wireOpacity={0.86} />
        <CadBoxes items={galleries} color={SCENE.concreteLight} edgeColor={SCENE.xrayWire} edgeOpacity={0.85} />
        <CadBoxes items={penstockRings} color={SCENE.steel} textureKind="steel" metalness={0.76} roughness={0.32} />
        <mesh geometry={penstockGeo}>
          <meshStandardMaterial color={SCENE.tealBright} roughness={0.24} metalness={0.3} transparent opacity={0.78} />
        </mesh>
        <TaperedMembers items={rebarMembers} color={SCENE.xrayRebar} metalness={0.35} roughness={0.34} radialSegments={6} castShadow={false} />
        {anchorHeads.map((pt, idx) => (
          <mesh key={idx} position={pt}>
            <sphereGeometry args={[0.045, 8, 8]} />
            <meshBasicMaterial color={SCENE.datumOrange} />
          </mesh>
        ))}
      </group>

      {/* Tier 3: Ogee Spillway Chute, Training Walls & Cantilevered Crest Roadway */}
      <group userData={{ bimTier: 3 }}>
        <CadSolid geometry={ogeeGeo} color={SCENE.concreteLight} thresholdAngle={26} edgeOpacity={0.22} />
        <CadBoxes items={trainingWalls} color={SCENE.concrete} edgeOpacity={0.22} />
        <CadBoxes items={crestBlocks} color={SCENE.concrete} edgeOpacity={0.22} />
        <CadBoxes items={crestAsphalt} color={SCENE.asphalt} textureKind="asphalt" roughness={0.92} edges={false} />
      </group>

      {/* Tier 4: Outer Envelope — Curved Barrel-Roof Powerhouse, Radial Tainter Gates, Hoist Gantry Bridge & Switchyard */}
      <group userData={{ bimTier: 4 }}>
        <CadSolid geometry={powerhouseGeo} color={SCENE.concreteLight} position={powerhousePos} thresholdAngle={26} edgeOpacity={0.24} />
        <CadBoxes items={powerhouseBlocks} color={SCENE.concrete} edgeOpacity={0.22} />
        <CadBoxes items={gateArms} color={SCENE.steel} textureKind="steel" metalness={0.78} roughness={0.3} edgeOpacity={0.2} />
        {[-1.29, -0.43, 0.43, 1.29].map((bx) => (
          <mesh key={bx} position={[bx, 2.34, damCurveZ(bx) - 0.08]} rotation={[0, 0, Math.PI / 2]} castShadow>
            <cylinderGeometry args={[0.42, 0.42, 0.68, 20, 1, true, -0.52, 1.04]} />
            <meshStandardMaterial color={SCENE.steel} metalness={0.78} roughness={0.3} side={THREE.DoubleSide} />
          </mesh>
        ))}
        {damBeacons.map((pt, idx) => (
          <mesh key={idx} position={pt}>
            <sphereGeometry args={[0.046, 10, 10]} />
            <meshBasicMaterial color={SCENE.datumOrange} />
          </mesh>
        ))}
      </group>

      <CadElevationCallout anchor={hwlCallout} offset={[-2.6, 0.85, 0]} label="HWL EL +184.0m" />
      <CadSpanDimension start={crestStart} end={crestEnd} witnessOffset={[0, 0, -0.55]} label="ARCH CREST 210m" />
    </group>
  );
}

/* ============================================================================
 * 5. TERRACED HILLSIDE PODIUM & 6-STORY STRUCTURAL BUILDING FRAME (system = 4)
 *    5-Tier BIM Showcase Asset: Stepped hillside retaining podium, 6-story
 *    moment-frame columns & PT floor slabs, central RC shear-wall elevator
 *    core, diagonal curtain-wall cutaway, X-Ray core/joint rebar & PT slab
 *    tendons, and excavated raft + deep bored caisson piles.
 * ============================================================================ */
export function BuildingStructure() {
  // Situated on the right-of-river hillside terrace (x = 2.8 .. 8.4, z = -1.8 .. 2.6)
  // Wait: let's place it cleanly at (-3.2 .. +3.2, z = -1.6 .. 2.4) bridged onto a sculpted hillside podium!
  const BX = 3.8;
  const BZ = 1.2;
  const baseElevation = useMemo(() => terrainHeight(BX, BZ) + 0.15, []);

  const {
    podiumSolids,
    farCaissons,
    floorSlabs,
    dropPanels,
    columnsAndBeams,
    roundColumns,
    shearCoreSolids,
    seismicBraces,
    curtainMullions,
    sunLouvers,
    roofEquipment,
    glazingPanels,
    xrayVolumes,
    rebarMembers,
    ptTendons,
    ptAnchors,
    roofBeacons,
    foundationCenter,
    roofCallout,
    dimStart,
    dimEnd,
  } = useMemo(() => {
    const podium: Member[] = [];
    const caissons: Member[] = [];
    const slabs: Member[] = [];
    const drops: Member[] = [];
    const frame: Member[] = [];
    const rCols: Member[] = [];
    const core: Member[] = [];
    const braces: Member[] = [];
    const mullions: Member[] = [];
    const louvers: Member[] = [];
    const glass: Member[] = [];
    const xrays: { center: Point; size: Point }[] = [];
    const rebar: Member[] = [];
    const tendons: Member[] = [];
    const anchors: Point[] = [];
    const rBeacons: Point[] = [];

    const gridX = [-2.4, -1.2, 0, 1.2, 2.4]; // 4 bays X = 4.8 units (48m)
    const gridZ = [-1.6, -0.53, 0.53, 1.6]; // 3 bays Z = 3.2 units (32m)
    const storyH = 0.56;
    const floors = 6;
    const y0 = baseElevation + 0.42;

    // 1. Terraced Concrete Hillside Podium, Retaining Walls, Grade Tie Beams, Entry Cheek Walls & Rear Caisson Piles (Tier 0)
    podium.push(
      { center: [BX - 0.6, y0 - 0.24, BZ], size: [4.2, 0.48, 3.8] },
      { center: [BX + 1.5, y0 - 0.24, BZ - 0.85], size: [2.2, 0.48, 2.1] },
      { center: [BX + 1.4, y0 - 0.24, BZ + 0.95], size: [2.1, 0.44, 1.6] },
      { center: [BX - 2.9, y0 - 0.34, BZ], size: [0.55, 0.28, 2.4] },
      { center: [BX - 3.35, y0 - 0.44, BZ], size: [0.45, 0.16, 2.0] },
      // Entry stair side cheek walls & hillside planter retaining curbs
      { center: [BX - 3.1, y0 - 0.26, BZ - 1.15], size: [0.95, 0.36, 0.14] },
      { center: [BX - 3.1, y0 - 0.26, BZ + 1.15], size: [0.95, 0.36, 0.14] },
      // Perimeter underground grade tie-beams linking rear caissons
      { center: [BX + 1.4, y0 - 0.56, BZ - 1.2], size: [1.4, 0.22, 0.24] },
      { center: [BX + 1.4, y0 - 0.56, BZ + 1.2], size: [1.4, 0.22, 0.24] }
    );
    for (const cxOff of [0.8, 2.0]) {
      for (const czOff of [-1.2, 0, 1.2]) {
        caissons.push(
          { center: [BX + cxOff, y0 - 1.05, BZ + czOff], size: [0.26, 1.15, 0.26] },
          { center: [BX + cxOff, y0 - 1.66, BZ + czOff], size: [0.36, 0.14, 0.36] }
        );
      }
    }

    // 2. Hollow Twin-Shaft RC Elevator/Stair Shear Core, Punched Doorways, Elevator Sheave & Scissor Stairwell (Tier 1 + Tier 2 X-Ray)
    const totalH = floors * storyH + 0.42;
    // Rear continuous shear wall + left/right outer core flank walls + central elevator/stair divider spine
    core.push(
      { center: [BX, y0 + totalH * 0.5, BZ - 0.5], size: [1.24, totalH, 0.14] },
      { center: [BX - 0.56, y0 + totalH * 0.5, BZ - 0.02], size: [0.14, totalH, 1.1] },
      { center: [BX + 0.56, y0 + totalH * 0.5, BZ - 0.02], size: [0.14, totalH, 1.1] },
      { center: [BX + 0.02, y0 + totalH * 0.5, BZ - 0.02], size: [0.11, totalH, 1.06] },
      // Chamfered architectural penthouse machine-room headhouse + overhanging slab cornice
      { center: [BX, y0 + totalH + 0.16, BZ - 0.02], size: [1.46, 0.3, 1.24] },
      { center: [BX, y0 + totalH + 0.33, BZ - 0.02], size: [1.6, 0.06, 1.38] },
    );
    // Front shear wall lintels framing punched elevator & stair lobby openings on every floor
    for (let f = 0; f < floors; f++) {
      const fy = y0 + (f + 1) * storyH;
      if (f >= 3) {
        core.push(
          { center: [BX - 0.42, fy - storyH * 0.5, BZ + 0.48], size: [0.36, storyH, 0.12] },
          { center: [BX + 0.42, fy - storyH * 0.5, BZ + 0.48], size: [0.36, storyH, 0.12] },
          { center: [BX, fy - 0.09, BZ + 0.48], size: [1.22, 0.18, 0.13] },
        );
      }
      // Mechanical louver vents along elevator core penthouse facade (top)
      if (f === floors - 1) {
        for (const lyOff of [0.09, 0.17, 0.25]) {
          braces.push({ center: [BX, y0 + totalH + lyOff, BZ + 0.61], size: [0.88, 0.022, 0.04] });
        }
      }
      // Scissor-stair concrete flight & mid-floor landing inside right shaft
      const stairZ0 = BZ - 0.22;
      const stairZ1 = BZ + 0.32;
      core.push({ center: [BX + 0.3, fy - storyH * 0.5, BZ - 0.34], size: [0.42, 0.05, 0.24] });
      braces.push(
        beam([BX + 0.16, fy - storyH + 0.04, stairZ1], [BX + 0.42, fy - storyH * 0.5, stairZ0], 0.036, 0.18),
        beam([BX + 0.42, fy - storyH * 0.5, stairZ0], [BX + 0.16, fy - 0.04, stairZ1], 0.036, 0.18),
      );
    }
    // Twin steel elevator guide rails, cab car frame, counterweight & overhead sheave drum + hoist cables
    braces.push(
      beam([BX - 0.42, y0 + 0.05, BZ + 0.18], [BX - 0.42, y0 + totalH - 0.06, BZ + 0.18], 0.02),
      beam([BX - 0.1, y0 + 0.05, BZ + 0.18], [BX - 0.1, y0 + totalH - 0.06, BZ + 0.18], 0.02),
      { center: [BX - 0.26, y0 + storyH * 1.4, BZ + 0.18], size: [0.28, 0.42, 0.3] },
      { center: [BX - 0.26, y0 + storyH * 1.63, BZ + 0.18], size: [0.3, 0.04, 0.32] },
      // Counterweight block & hoist cable pair running to penthouse traction drum
      { center: [BX - 0.26, y0 + storyH * 3.85, BZ - 0.32], size: [0.22, 0.28, 0.08] },
      beam([BX - 0.26, y0 + storyH * 1.65, BZ + 0.18], [BX - 0.26, y0 + totalH - 0.04, BZ + 0.18], 0.012),
      beam([BX - 0.26, y0 + storyH * 3.99, BZ - 0.32], [BX - 0.26, y0 + totalH - 0.04, BZ - 0.32], 0.012),
      { center: [BX - 0.26, y0 + totalH - 0.04, BZ - 0.07], size: [0.18, 0.18, 0.56] },
    );
    // Diagonal steel Buckling-Restrained Seismic Chevron Braces (BRBs) with gusset plates & damper sleeves
    for (let f = 0; f < floors; f++) {
      const yb = y0 + f * storyH;
      const yt = y0 + (f + 1) * storyH;
      const xL = BX + gridX[3];
      const xR = BX + gridX[4];
      const xM = (xL + xR) * 0.5;
      for (const bzSide of [gridZ[0], gridZ[3]]) {
        braces.push(
          beam([xL, yb + 0.06, BZ + bzSide], [xM, yt - 0.08, BZ + bzSide], 0.036),
          beam([xR, yb + 0.06, BZ + bzSide], [xM, yt - 0.08, BZ + bzSide], 0.036),
          // Collared BRB yielding-core mid-brace sleeves
          beam([THREE.MathUtils.lerp(xL, xM, 0.35), THREE.MathUtils.lerp(yb + 0.06, yt - 0.08, 0.35), BZ + bzSide], [THREE.MathUtils.lerp(xL, xM, 0.65), THREE.MathUtils.lerp(yb + 0.06, yt - 0.08, 0.65), BZ + bzSide], 0.056),
          beam([THREE.MathUtils.lerp(xR, xM, 0.35), THREE.MathUtils.lerp(yb + 0.06, yt - 0.08, 0.35), BZ + bzSide], [THREE.MathUtils.lerp(xR, xM, 0.65), THREE.MathUtils.lerp(yb + 0.06, yt - 0.08, 0.65), BZ + bzSide], 0.056),
          // Top apex & corner steel gusset connection plates
          { center: [xM, yt - 0.1, BZ + bzSide], size: [0.18, 0.12, 0.05] },
          { center: [xL + 0.06, yb + 0.1, BZ + bzSide], size: [0.12, 0.1, 0.05] },
          { center: [xR - 0.06, yb + 0.1, BZ + bzSide], size: [0.12, 0.1, 0.05] },
        );
      }
    }
    xrays.push({ center: [BX, y0 + totalH * 0.24, BZ + 0.24], size: [1.18, totalH * 0.48, 0.64] });
    rebar.push(
      ...buildRebarCageMembers([BX, y0 + totalH * 0.24, BZ + 0.24], [1.08, totalH * 0.46, 0.56], 6, 7, 4, 0.015),
      // Diagonal seismic coupling-beam cross bars inside shear core doorway headers
      beam([BX - 0.36, y0 + 0.45, BZ + 0.48], [BX + 0.36, y0 + 0.72, BZ + 0.48], 0.016),
      beam([BX - 0.36, y0 + 0.72, BZ + 0.48], [BX + 0.36, y0 + 0.45, BZ + 0.48], 0.016),
      beam([BX - 0.36, y0 + 1.02, BZ + 0.48], [BX + 0.36, y0 + 1.28, BZ + 0.48], 0.016),
      beam([BX - 0.36, y0 + 1.28, BZ + 0.48], [BX + 0.36, y0 + 1.02, BZ + 0.48], 0.016)
    );

    // 3. 6-Story Moment-Frame Columns + Primary Girders (Tier 1), Drop-Panel Slabs (Tier 3) & X-Ray Peel-Back (Tier 2)
    for (let f = 0; f < floors; f++) {
      const fy = y0 + (f + 1) * storyH;
      const colMidY = fy - storyH * 0.5;

      for (let ix = 0; ix < gridX.length; ix++) {
        for (let iz = 0; iz < gridZ.length; iz++) {
          const cx = BX + gridX[ix];
          const cz = BZ + gridZ[iz];
          const isFrontCutCorner = ix <= 1 && iz >= 2 && f <= 2;
          if (!isFrontCutCorner) {
            rCols.push({ center: [cx, colMidY, cz], size: [0.16, storyH, 0.16] });
            drops.push({ center: [cx, fy - 0.055, cz], size: [0.46, 0.045, 0.46] });
          } else {
            xrays.push({ center: [cx, colMidY, cz], size: [0.18, storyH, 0.18] });
            rebar.push(...buildRebarCageMembers([cx, colMidY, cz], [0.13, storyH * 0.96, 0.13], 2, 4, 2, 0.013));
          }

          // Longitudinal X moment-frame girders along every Z grid line
          if (ix < gridX.length - 1) {
            const xMid = BX + (gridX[ix] + gridX[ix + 1]) * 0.5;
            const bw = gridX[ix + 1] - gridX[ix];
            const isXrayBeam = ix <= 1 && iz >= 2 && f <= 2;
            if (!isXrayBeam) {
              frame.push({ center: [xMid, fy - 0.09, cz], size: [bw - 0.14, 0.11, 0.13] });
            } else {
              rebar.push(...buildRebarCageMembers([xMid, fy - 0.08, cz], [bw - 0.12, 0.09, 0.11], 5, 2, 2, 0.012));
            }
          }
          // Transverse Z moment-frame girders along every X grid line
          if (iz < gridZ.length - 1) {
            const zMid = BZ + (gridZ[iz] + gridZ[iz + 1]) * 0.5;
            const bd = gridZ[iz + 1] - gridZ[iz];
            const isXrayBeamZ = ix <= 1 && iz === 2 && f <= 2;
            if (!isXrayBeamZ) {
              frame.push({ center: [cx, fy - 0.09, zMid], size: [0.13, 0.11, bd - 0.14] });
            }
          }
        }
      }

      // Floor slabs per bay + Draped PT slab tendons & live-end orange stressing anchors
      for (let bx = 0; bx < gridX.length - 1; bx++) {
        const xMid = BX + (gridX[bx] + gridX[bx + 1]) * 0.5;
        const bw = gridX[bx + 1] - gridX[bx];
        for (let bz = 0; bz < gridZ.length - 1; bz++) {
          const zMid = BZ + (gridZ[bz] + gridZ[bz + 1]) * 0.5;
          const bd = gridZ[bz + 1] - gridZ[bz];
          const isXrayBay = bx <= 1 && bz === 2 && f <= 2;

          if (!isXrayBay) {
            slabs.push({ center: [xMid, fy, zMid], size: [bw + 0.14, 0.08, bd + 0.14] });
          } else {
            xrays.push({ center: [xMid, fy, zMid], size: [bw, 0.085, bd] });
            for (const txOff of [-0.4, -0.14, 0.14, 0.4]) {
              tendons.push(beam([xMid + txOff, fy + 0.006, zMid - bd * 0.48], [xMid + txOff, fy - 0.012, zMid + bd * 0.48], 0.016));
            }
            anchors.push([xMid - 0.26, fy, zMid + bd * 0.5], [xMid + 0.26, fy, zMid + bd * 0.5]);
            for (const tzOff of [-0.36, -0.12, 0.12, 0.36]) {
              rebar.push(beam([xMid - bw * 0.48, fy - 0.018, zMid + tzOff], [xMid + bw * 0.48, fy - 0.018, zMid + tzOff], 0.013));
            }
          }
        }
      }

      // 4. Outer Curtain-Wall Architectural Envelope, Brise-Soleil Sun Louvers & Rooftop Screen (Tier 4)
      for (let bx = 0; bx < gridX.length - 1; bx++) {
        const xMid = BX + (gridX[bx] + gridX[bx + 1]) * 0.5;
        const bw = gridX[bx + 1] - gridX[bx];
        glass.push({ center: [xMid, colMidY, BZ + gridZ[0] - 0.04], size: [bw - 0.04, storyH - 0.06, 0.03] });
        mullions.push(
          { center: [xMid - bw * 0.25, colMidY, BZ + gridZ[0] - 0.05], size: [0.03, storyH, 0.04] },
          { center: [xMid + bw * 0.25, colMidY, BZ + gridZ[0] - 0.05], size: [0.03, storyH, 0.04] },
          { center: [xMid, fy, BZ + gridZ[0] - 0.06], size: [bw, 0.055, 0.05] }
        );
        if (bx >= 2 || f === floors - 1) {
          glass.push({ center: [xMid, colMidY, BZ + gridZ[3] + 0.04], size: [bw - 0.04, storyH - 0.06, 0.03] });
          mullions.push(
            { center: [xMid - bw * 0.25, colMidY, BZ + gridZ[3] + 0.05], size: [0.03, storyH, 0.04] },
            { center: [xMid + bw * 0.25, colMidY, BZ + gridZ[3] + 0.05], size: [0.03, storyH, 0.04] },
            { center: [xMid, fy, BZ + gridZ[3] + 0.06], size: [bw, 0.06, 0.05] }
          );
          louvers.push({ center: [xMid, fy - 0.04, BZ + gridZ[3] + 0.14], size: [bw - 0.02, 0.024, 0.16] });
        }
      }
      for (let bz = 0; bz < gridZ.length - 1; bz++) {
        const zMid = BZ + (gridZ[bz] + gridZ[bz + 1]) * 0.5;
        const bd = gridZ[bz + 1] - gridZ[bz];
        glass.push({ center: [BX + gridX[4] + 0.04, colMidY, zMid], size: [0.03, storyH - 0.06, bd - 0.04] });
        mullions.push(
          { center: [BX + gridX[4] + 0.05, colMidY, zMid - bd * 0.25], size: [0.04, storyH, 0.03] },
          { center: [BX + gridX[4] + 0.05, colMidY, zMid + bd * 0.25], size: [0.04, storyH, 0.03] }
        );
        louvers.push({ center: [BX + gridX[4] + 0.14, fy - 0.04, zMid], size: [0.16, 0.024, bd - 0.02] });
      }
    }

    // Cantilevered architectural ground-floor entrance canopy, upper balconies & rooftop MEP plinths (Tier 3)
    const roofY = y0 + floors * storyH;
    slabs.push(
      { center: [BX - 2.86, y0 + storyH, BZ], size: [0.86, 0.08, 2.25] },
      { center: [BX + 2.76, y0 + storyH * 4, BZ + 1.1], size: [0.52, 0.075, 1.15] },
      { center: [BX + 2.76, y0 + storyH * 5, BZ + 1.1], size: [0.52, 0.075, 1.15] },
      { center: [BX - 1.55, roofY + 0.06, BZ - 0.75], size: [1.25, 0.08, 1.15] }
    );

    // Rooftop perimeter balustrade, tilted PV solar canopy array, cylindrical cooling towers & comms mast (Tier 4)
    louvers.push(
      { center: [BX + 1.15, roofY + 0.34, BZ], size: [2.1, 0.035, 2.6] },
      // Rooftop perimeter architectural parapet rail
      { center: [BX, roofY + 0.14, BZ - 1.62], size: [4.86, 0.18, 0.05] },
      { center: [BX, roofY + 0.14, BZ + 1.62], size: [4.86, 0.18, 0.05] },
      { center: [BX - 2.42, roofY + 0.14, BZ], size: [0.05, 0.18, 3.24] },
      { center: [BX + 2.42, roofY + 0.14, BZ], size: [0.05, 0.18, 3.24] }
    );
    const roofSteelCyls: Member[] = [
      { center: [BX + 0.25, roofY + 0.17, BZ - 1.1], size: [0.065, 0.34, 0.065] },
      { center: [BX + 2.05, roofY + 0.17, BZ - 1.1], size: [0.065, 0.34, 0.065] },
      { center: [BX + 0.25, roofY + 0.17, BZ + 1.1], size: [0.065, 0.34, 0.065] },
      { center: [BX + 2.05, roofY + 0.17, BZ + 1.1], size: [0.065, 0.34, 0.065] },
      // Cylindrical rooftop cooling-tower fan shrouds
      { center: [BX - 1.72, roofY + 0.25, BZ - 0.92], size: [0.44, 0.34, 0.44] },
      { center: [BX - 1.18, roofY + 0.25, BZ - 0.92], size: [0.44, 0.34, 0.44] },
      { center: [BX - 1.45, roofY + 0.23, BZ - 0.4], size: [0.36, 0.28, 0.36] },
    ];
    // Tilted photovoltaic solar panel rows mounted atop the rooftop canopy
    for (const pvX of [BX + 0.48, BX + 1.15, BX + 1.82]) {
      mullions.push({ center: [pvX, roofY + 0.43, BZ], size: [0.54, 0.03, 2.35], rotation: [0, 0, -0.22] });
    }
    // Penthouse communications & lightning arrestor mast + orange aviation obstruction beacon
    mullions.push(
      beam([BX, y0 + totalH + 0.32, BZ], [BX, y0 + totalH + 1.15, BZ], 0.022),
      { center: [BX, y0 + totalH + 0.86, BZ], size: [0.42, 0.03, 0.03] }
    );
    rBeacons.push([BX, y0 + totalH + 1.18, BZ]);

    return {
      podiumSolids: podium,
      farCaissons: caissons,
      floorSlabs: slabs,
      dropPanels: drops,
      columnsAndBeams: frame,
      roundColumns: rCols,
      shearCoreSolids: core,
      seismicBraces: braces,
      curtainMullions: mullions,
      sunLouvers: louvers,
      roofEquipment: roofSteelCyls,
      glazingPanels: glass,
      xrayVolumes: xrays,
      rebarMembers: rebar,
      ptTendons: tendons,
      ptAnchors: anchors,
      roofBeacons: rBeacons,
      foundationCenter: [BX - 1.35, y0 - 0.32, BZ + 1.15] as Point,
      roofCallout: [BX + 0.78, y0 + totalH + 0.32, BZ] as Point,
      dimStart: [BX - 2.4, y0 - 0.38, BZ + 2.55] as Point,
      dimEnd: [BX + 2.4, y0 - 0.38, BZ + 2.55] as Point,
    };
  }, [baseElevation]);

  return (
    <group>
      {/* Tier 0: Terraced Hillside Podium, Rear Caissons & Excavated Bored Caisson Foundation */}
      <group userData={{ bimTier: 0 }}>
        <CadBoxes items={podiumSolids} color={SCENE.footing} edgeOpacity={0.22} />
        <TaperedMembers items={farCaissons} color={SCENE.concreteDark} roughness={0.82} radialSegments={16} />
        <BoredPileFoundation
          center={foundationCenter}
          capSize={[2.35, 0.42, 1.95]}
          pileCountX={3}
          pileCountZ={2}
          pileDepth={1.4}
          pileRadius={0.14}
        />
      </group>

      {/* Tier 1: Primary RC Shear-Wall Core, Moment-Frame Columns/Girders, BRB Seismic Braces & Elevator Core */}
      <group userData={{ bimTier: 1 }}>
        <CadBoxes items={shearCoreSolids} color={SCENE.concrete} edgeOpacity={0.22} />
        <TaperedMembers items={roundColumns} color={SCENE.concreteLight} topScale={1.06} radialSegments={16} />
        <CadBoxes items={columnsAndBeams} color={SCENE.concreteLight} edgeOpacity={0.2} />
        <CadBoxes items={seismicBraces} color={SCENE.steel} textureKind="steel" metalness={0.8} roughness={0.28} edgeOpacity={0.2} />
      </group>

      {/* Tier 2: Surgical 5-Layer BIM X-Ray Cutaway Corner, Coupled Rebar Cages & PT Slab Tendons */}
      <group userData={{ bimTier: 2 }}>
        {xrayVolumes.map((v, idx) => (
          <XRayBox key={idx} center={v.center} size={v.size} opacity={0.22} />
        ))}
        <TaperedMembers items={rebarMembers} color={SCENE.xrayRebar} metalness={0.35} roughness={0.34} radialSegments={6} castShadow={false} />
        <TaperedMembers items={ptTendons} color={SCENE.tealBright} metalness={0.45} roughness={0.28} radialSegments={8} castShadow={false} />
        {ptAnchors.map((pt, idx) => (
          <mesh key={idx} position={pt}>
            <sphereGeometry args={[0.04, 8, 8]} />
            <meshBasicMaterial color={SCENE.datumOrange} />
          </mesh>
        ))}
      </group>

      {/* Tier 3: Post-Tensioned Concrete Floor Slabs, Entrance Canopy, Balconies & Drop-Panel Capitals */}
      <group userData={{ bimTier: 3 }}>
        <CadBoxes items={floorSlabs} color={SCENE.concrete} edgeOpacity={0.22} />
        <CadBoxes items={dropPanels} color={SCENE.concreteLight} edgeOpacity={0.18} />
      </group>

      {/* Tier 4: Outer Curtain-Wall Mullions, Sun Louvers, PV Solar Canopy, Cooling Towers & Glazing */}
      <group userData={{ bimTier: 4 }}>
        <CadBoxes items={curtainMullions} color={SCENE.steel} textureKind="steel" metalness={0.78} roughness={0.28} edges={false} />
        <CadBoxes items={sunLouvers} color={SCENE.hardware} textureKind="hardware" metalness={0.7} roughness={0.34} edgeOpacity={0.2} />
        <TaperedMembers items={roofEquipment} color={SCENE.steel} textureKind="steel" metalness={0.78} roughness={0.3} radialSegments={20} />
        {glazingPanels.map((g, idx) => (
          <mesh key={idx} position={g.center}>
            <boxGeometry args={g.size} />
            <meshStandardMaterial color="#a9cde6" roughness={0.12} metalness={0.52} transparent opacity={0.38} depthWrite={false} />
          </mesh>
        ))}
        {roofBeacons.map((pt, idx) => (
          <mesh key={idx} position={pt}>
            <sphereGeometry args={[0.046, 10, 10]} />
            <meshBasicMaterial color={SCENE.datumOrange} />
          </mesh>
        ))}
      </group>

      <CadElevationCallout anchor={roofCallout} offset={[1.95, 0.1, 0]} label="EL +156.0m · 6F CORE" />
      <CadSpanDimension start={dimStart} end={dimEnd} witnessOffset={[0, 0, 0.55]} label="FRAME GRID 48m × 32m" />
    </group>
  );
}
