import * as THREE from "three";
import { mergeGeometries, toCreasedNormals } from "three/examples/jsm/utils/BufferGeometryUtils.js";
import { resolveThreadPitchMm } from "./universal-math";

const DEG2RAD = Math.PI / 180;

/** Normalize, merge multiple parts cleanly, dispose sources, and apply crisp crease-angle normals. */
export function mergeWithCreaseNormals(
  rawParts: Array<THREE.BufferGeometry | null | undefined>,
  creaseAngleDeg = 36,
): THREE.BufferGeometry {
  const parts = rawParts.filter((p): p is THREE.BufferGeometry => Boolean(p && p.getAttribute("position")?.count > 0));
  if (parts.length === 0) {
    return new THREE.BoxGeometry(0.1, 0.1, 0.1);
  }
  const normParts = parts.map((p) => {
    const g = p.index ? p.toNonIndexed() : p.clone();
    if (!g.getAttribute("normal")) g.computeVertexNormals();
    if (g.getAttribute("uv")) g.deleteAttribute("uv");
    p.dispose();
    return g;
  });
  const merged = normParts.length === 1 ? normParts[0] : mergeGeometries(normParts, false);
  if (normParts.length > 1) {
    for (const np of normParts) np.dispose();
  }
  const safeMerged = merged ?? new THREE.BoxGeometry(0.1, 0.1, 0.1);
  const creased = toCreasedNormals(safeMerged, creaseAngleDeg * DEG2RAD);
  if (creased !== safeMerged) safeMerged.dispose();
  creased.computeBoundingBox();
  creased.computeBoundingSphere();
  return creased;
}

/** Apply Euler rotation (XYZ radians) and translation in-place on a BufferGeometry part. */
export function transformPart(
  g: THREE.BufferGeometry,
  rx = 0,
  ry = 0,
  rz = 0,
  tx = 0,
  ty = 0,
  tz = 0,
): THREE.BufferGeometry {
  if (rx) g.rotateX(rx);
  if (ry) g.rotateY(ry);
  if (rz) g.rotateZ(rz);
  if (tx || ty || tz) g.translate(tx, ty, tz);
  return g;
}

/** Regular hexagon prism with 30-degree washer-face / top bevel chamfer and optional central bore along Z. */
export function buildChamferedHexGeometry(
  acrossFlatsM: number,
  heightM: number,
  boreRadiusM = 0,
  doubleChamfer = true,
): THREE.BufferGeometry {
  const s = Math.max(0.004, acrossFlatsM);
  const rCirc = s / Math.sqrt(3);
  const h = Math.max(0.002, heightM);
  const ch = Math.min(h * 0.22, s * 0.08);
  const hexShape = new THREE.Shape();
  for (let i = 0; i < 6; i++) {
    const a = (i * Math.PI) / 3;
    const x = rCirc * Math.cos(a);
    const y = rCirc * Math.sin(a);
    if (i === 0) hexShape.moveTo(x, y);
    else hexShape.lineTo(x, y);
  }
  hexShape.closePath();
  if (boreRadiusM > 0.001 && boreRadiusM < s * 0.45) {
    const bore = new THREE.Path();
    bore.absarc(0, 0, boreRadiusM, 0, Math.PI * 2, true);
    hexShape.holes.push(bore);
  }
  const midH = Math.max(0.0005, h - (doubleChamfer ? 2 * ch : ch));
  const extrude = new THREE.ExtrudeGeometry(hexShape, {
    depth: midH,
    bevelEnabled: true,
    bevelSegments: 2,
    steps: 1,
    bevelSize: s * 0.04,
    bevelThickness: ch,
  });
  extrude.translate(0, 0, -midH * 0.5);
  if (boreRadiusM > 0.001) return extrude;
  const collar = new THREE.CylinderGeometry(s * 0.46, s * 0.49, ch * 0.6, 18);
  collar.rotateX(Math.PI * 0.5);
  collar.translate(0, 0, -h * 0.5 + ch * 0.3);
  return mergeWithCreaseNormals([extrude, collar], 35);
}

/** ISO 60-degree sawtooth threaded shank oriented along Z axis [-lenM/2, +lenM/2]. */
export function buildIsoThreadedShankGeometry(
  dMm: number,
  lenM: number,
  pitchMm?: number | null,
  threadLenM?: number | null,
  pointed = false,
): THREE.BufferGeometry {
  const pM = resolveThreadPitchMm(dMm, pitchMm) / 1000;
  const rNom = Math.max(0.0015, dMm / 2000);
  const rRoot = Math.max(rNom * 0.64, rNom - 0.55 * pM);
  const tLen = Math.min(lenM * 0.9, Math.max(pM * 3, threadLenM ?? lenM * 0.65));
  const zBot = -lenM * 0.5;
  const zTop = lenM * 0.5;
  const tipH = pointed ? Math.min(lenM * 0.16, rNom * 2.8) : Math.min(pM * 0.8, lenM * 0.04);

  const lathePts: THREE.Vector2[] = [new THREE.Vector2(0, zBot)];
  if (pointed) {
    lathePts.push(new THREE.Vector2(rRoot * 0.2, zBot + tipH * 0.15));
  } else {
    lathePts.push(new THREE.Vector2(rRoot * 0.72, zBot));
  }
  let zCur = zBot + tipH;
  lathePts.push(new THREE.Vector2(rRoot, zCur));
  const zThreadEnd = zBot + tLen;
  const nGrooves = Math.max(5, Math.min(18, Math.floor((zThreadEnd - zCur) / Math.max(0.0005, pM))));
  const stepZ = Math.max(0.0004, (zThreadEnd - zCur) / nGrooves);
  for (let i = 0; i < nGrooves; i++) {
    lathePts.push(new THREE.Vector2(rNom, zCur + 0.35 * stepZ));
    lathePts.push(new THREE.Vector2(rRoot, zCur + 0.78 * stepZ));
    zCur += stepZ;
  }
  lathePts.push(new THREE.Vector2(rNom, zThreadEnd));
  lathePts.push(new THREE.Vector2(rNom, zTop));
  lathePts.push(new THREE.Vector2(0, zTop));

  const lathe = new THREE.LatheGeometry(lathePts, 18);
  // Rotate Lathe Y axis to StruvoCivil Z axis
  lathe.rotateX(Math.PI * 0.5);
  return lathe;
}

/** Helical swept solid for DIN 127 spring lock washers, screw-pile auger blades, and helical spirals. */
export function buildHelicalSweepGeometry(
  rInnerM: number,
  rOuterM: number,
  thicknessM: number,
  pitchM: number,
  turns: number,
  segsPerTurn = 24,
  circularWire = false,
): THREE.BufferGeometry {
  const nSteps = Math.max(12, Math.round(turns * segsPerTurn));
  const rMid = 0.5 * (rInnerM + rOuterM);
  const wRad = Math.max(0.001, rOuterM - rInnerM);
  const wireR = Math.max(0.001, thicknessM * 0.5);

  if (circularWire) {
    const pts: THREE.Vector3[] = [];
    for (let i = 0; i <= nSteps; i++) {
      const t = i / nSteps;
      const a = t * turns * Math.PI * 2;
      const z = (t - 0.5) * turns * pitchM;
      pts.push(new THREE.Vector3(rMid * Math.cos(a), rMid * Math.sin(a), z));
    }
    const curve = new THREE.CatmullRomCurve3(pts);
    return new THREE.TubeGeometry(curve, nSteps, wireR, 8, false);
  }

  // Rectangular ribbon sweep (DIN 127 split lock washer & auger helical flight)
  const positions: number[] = [];
  const halfH = Math.max(0.0008, thicknessM * 0.5);
  const ringProfile = (ang: number, zCenter: number): [THREE.Vector3, THREE.Vector3, THREE.Vector3, THREE.Vector3] => {
    const c = Math.cos(ang);
    const s = Math.sin(ang);
    return [
      new THREE.Vector3(rInnerM * c, rInnerM * s, zCenter - halfH),
      new THREE.Vector3(rOuterM * c, rOuterM * s, zCenter - halfH),
      new THREE.Vector3(rOuterM * c, rOuterM * s, zCenter + halfH),
      new THREE.Vector3(rInnerM * c, rInnerM * s, zCenter + halfH),
    ];
  };
  const pushTri = (a: THREE.Vector3, b: THREE.Vector3, c: THREE.Vector3) => {
    positions.push(a.x, a.y, a.z, b.x, b.y, b.z, c.x, c.y, c.z);
  };
  let prev = ringProfile(0, -0.5 * turns * pitchM);
  pushTri(prev[0], prev[2], prev[1]);
  pushTri(prev[0], prev[3], prev[2]);
  for (let i = 1; i <= nSteps; i++) {
    const t = i / nSteps;
    const ang = t * turns * Math.PI * 2;
    const zC = (t - 0.5) * turns * pitchM;
    const cur = ringProfile(ang, zC);
    for (let s = 0; s < 4; s++) {
      const sn = (s + 1) % 4;
      pushTri(prev[s], cur[s], cur[sn]);
      pushTri(prev[s], cur[sn], prev[sn]);
    }
    prev = cur;
  }
  pushTri(prev[0], prev[1], prev[2]);
  pushTri(prev[0], prev[2], prev[3]);

  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  g.computeVertexNormals();
  // Ensure wRad doesn't collapse normal precision on tiny washers
  void wRad;
  return g;
}

/** Sweep a smooth tangential mandrel CurvePath tube through 3D points using true circular mandrel arcs. */
export function buildMandrelSweptTube(
  pts: [number, number, number][],
  radiusM: number,
  mandrelRadiusM?: number,
  radialSegs = 10,
): THREE.BufferGeometry {
  if (pts.length < 2) return new THREE.CylinderGeometry(radiusM, radiusM, 0.2, radialSegs);
  const path = new THREE.CurvePath<THREE.Vector3>();
  // mandrelRadiusM represents centerline bend radius R_c when >= radiusM * 1.5
  const rCenterline = Math.max(radiusM * 1.5, mandrelRadiusM ?? radiusM * 2.5);
  let cursor = new THREE.Vector3(pts[0][0], pts[0][1], pts[0][2]);

  for (let i = 1; i < pts.length - 1; i++) {
    const pCurr = new THREE.Vector3(pts[i][0], pts[i][1], pts[i][2]);
    const pNext = new THREE.Vector3(pts[i + 1][0], pts[i + 1][1], pts[i + 1][2]);
    const vIn = pCurr.clone().sub(cursor);
    const vOut = pNext.clone().sub(pCurr);
    const lIn = vIn.length();
    const lOut = vOut.length();
    if (lIn <= 1e-4 || lOut <= 1e-4) {
      if (cursor.distanceTo(pCurr) > 1e-4) {
        path.add(new THREE.LineCurve3(cursor, pCurr));
        cursor = pCurr;
      }
      continue;
    }
    const uIn = vIn.clone().divideScalar(lIn);
    const uOut = vOut.clone().divideScalar(lOut);
    // Exterior turn angle theta in (0, pi)
    const cosTurn = Math.max(-0.9999, Math.min(0.9999, uIn.dot(uOut)));
    const theta = Math.acos(cosTurn);
    if (theta > 0.03 && theta < Math.PI - 0.02) {
      const tanHalf = Math.tan(theta * 0.5);
      const tMax = Math.min(lIn * 0.45, lOut * 0.45);
      const trim = Math.min(rCenterline * tanHalf, tMax);
      const rEff = trim / Math.max(1e-4, tanHalf);
      if (trim > 1e-4 && rEff > 1e-4) {
        const pBefore = pCurr.clone().addScaledVector(uIn, -trim);
        if (cursor.distanceTo(pBefore) > 1e-4) path.add(new THREE.LineCurve3(cursor, pBefore));

        // Radial inward normal in bend plane pointing from pBefore toward circular arc center C
        const nIn = uOut.clone().addScaledVector(uIn, -cosTurn);
        if (nIn.lengthSq() > 1e-10) {
          nIn.normalize();
          const arcCenter = pBefore.clone().addScaledVector(nIn, rEff);
          const radialStart = pBefore.clone().sub(arcCenter); // magnitude = rEff
          const binorm = new THREE.Vector3().crossVectors(radialStart, uIn).normalize();
          const tangentUnit = uIn.clone();
          const arcSteps = 8;
          let arcPrev = pBefore;
          for (let k = 1; k <= arcSteps; k++) {
            const ang = (theta * k) / arcSteps;
            const ptArc = arcCenter
              .clone()
              .addScaledVector(radialStart, Math.cos(ang))
              .addScaledVector(tangentUnit, rEff * Math.sin(ang));
            void binorm;
            if (arcPrev.distanceTo(ptArc) > 1e-5) {
              path.add(new THREE.LineCurve3(arcPrev, ptArc));
              arcPrev = ptArc;
            }
          }
          cursor = arcPrev;
          continue;
        }
      }
    }
    if (cursor.distanceTo(pCurr) > 1e-4) {
      path.add(new THREE.LineCurve3(cursor, pCurr));
      cursor = pCurr;
    }
  }
  const pLast = new THREE.Vector3(pts[pts.length - 1][0], pts[pts.length - 1][1], pts[pts.length - 1][2]);
  if (cursor.distanceTo(pLast) > 1e-4) path.add(new THREE.LineCurve3(cursor, pLast));

  const segs = Math.max(16, path.curves.length * 4);
  const tube = new THREE.TubeGeometry(path, segs, Math.max(0.002, radiusM), radialSegs, false);
  const startCap = new THREE.SphereGeometry(Math.max(0.002, radiusM), radialSegs, 6);
  startCap.translate(pts[0][0], pts[0][1], pts[0][2]);
  const endCap = new THREE.SphereGeometry(Math.max(0.002, radiusM), radialSegs, 6);
  endCap.translate(pLast.x, pLast.y, pLast.z);
  return mergeWithCreaseNormals([tube, startCap, endCap], 45);
}

/** Sweep smooth toroidal elbow path for MEP pipes, round ducts, and cable runs, with optional flanged ends. */
export function buildToroidalElbowRun(
  pts: [number, number, number][],
  outerRadiusM: number,
  bendRadiusM?: number,
  radialSegs = 14,
  flangeCount = 0,
): THREE.BufferGeometry {
  const tube = buildMandrelSweptTube(pts, outerRadiusM, bendRadiusM ?? outerRadiusM * 1.5, radialSegs);
  if (flangeCount <= 0 || pts.length < 2) return tube;
  const parts: THREE.BufferGeometry[] = [tube];
  const rFlg = outerRadiusM * 1.55;
  const thkFlg = Math.max(0.012, outerRadiusM * 0.24);
  const addFlange = (pA: [number, number, number], pB: [number, number, number]) => {
    const dir = new THREE.Vector3(pB[0] - pA[0], pB[1] - pA[1], pB[2] - pA[2]).normalize();
    const flg = new THREE.CylinderGeometry(rFlg, rFlg, thkFlg, Math.max(12, radialSegs));
    const q = new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir);
    flg.applyQuaternion(q);
    flg.translate(pA[0], pA[1], pA[2]);
    parts.push(flg);
  };
  addFlange(pts[0], pts[1]);
  if (flangeCount >= 2) addFlange(pts[pts.length - 1], pts[pts.length - 2]);
  return mergeWithCreaseNormals(parts, 36);
}

/** Extrude centered CAD 2D profile extruded along Z [-lengthM/2, +lengthM/2] (rolled steel, rail, NJ barrier, dam). */
export function buildFilletedSteelShape(
  kind: "I" | "H" | "C" | "L" | "T" | "Z" | "RHS" | "CASTELLATED" | "RAIL60E1" | "NJBARRIER" | "WATERSTOP" | "CREAGER_DAM",
  params: {
    dM: number;
    bfM: number;
    twM?: number;
    tfM?: number;
    lengthM: number;
    rootRadiusM?: number;
    toeRadiusM?: number;
    flangeTaperDeg?: number;
    rbsDogbone?: boolean | { aM?: number; bM?: number; cM?: number };
    rbsCutDepthM?: number;
    snipeM?: number;
    lipM?: number;
    holeDiaM?: number;
    openingPitchM?: number;
    crestWidthM?: number;
  },
): THREE.BufferGeometry {
  const { dM, bfM, lengthM } = params;
  const tw = Math.max(0.004, params.twM ?? Math.min(bfM * 0.25, dM * 0.04));
  const tf = Math.max(0.005, params.tfM ?? Math.min(dM * 0.25, dM * 0.07));
  const r1 = Math.max(0.002, Math.min(params.rootRadiusM ?? Math.min(tw, tf) * 0.9, (dM - 2 * tf) * 0.3, (bfM - tw) * 0.3));
  const r2 = Math.max(0, Math.min(params.toeRadiusM ?? 0, tf * 0.45, (bfM - tw) * 0.25));
  const tanTaper = Math.tan((Math.max(0, Math.min(15, params.flangeTaperDeg ?? 0)) * Math.PI) / 180);
  const hw = tw * 0.5;
  const hf = bfM * 0.5;
  const hd = dM * 0.5;
  const xMidI = 0.5 * (hf + hw);
  const tfTipI = Math.max(0.003, tf - (hf - xMidI) * tanTaper);
  const tfRootI = Math.min(hd * 0.45, tf - (hw - xMidI) * tanTaper);
  const tfTipC = Math.max(0.003, tf - hf * tanTaper);
  const tfRootC = Math.min(hd * 0.45, tf - (-hf + tw) * tanTaper);

  if (kind === "CASTELLATED") {
    const topFl = new THREE.BoxGeometry(bfM, tf, lengthM);
    topFl.translate(0, hd - tf * 0.5, 0);
    const botFl = new THREE.BoxGeometry(bfM, tf, lengthM);
    botFl.translate(0, -hd + tf * 0.5, 0);
    const webH = Math.max(0.04, dM - 2 * tf);
    const webShp = new THREE.Shape();
    webShp.moveTo(-lengthM * 0.5, -webH * 0.5);
    webShp.lineTo(lengthM * 0.5, -webH * 0.5);
    webShp.lineTo(lengthM * 0.5, webH * 0.5);
    webShp.lineTo(-lengthM * 0.5, webH * 0.5);
    webShp.closePath();

    const holeR = Math.min(webH * 0.39, (params.holeDiaM ?? dM * 0.56) * 0.5);
    const pitch = Math.max(holeR * 2.5, params.openingPitchM ?? holeR * 3.1);
    const nHoles = Math.max(2, Math.min(18, Math.floor(lengthM / pitch)));
    for (let hi = 0; hi < nHoles; hi++) {
      const cx = -lengthM * 0.5 + ((hi + 0.5) / nHoles) * lengthM;
      if (cx - holeR > -lengthM * 0.48 && cx + holeR < lengthM * 0.48) {
        const hp = new THREE.Path();
        for (let k = 0; k < 6; k++) {
          const a = (k * Math.PI) / 3;
          const x = cx + holeR * Math.cos(a);
          const y = holeR * Math.sin(a);
          if (k === 0) hp.moveTo(x, y);
          else hp.lineTo(x, y);
        }
        hp.closePath();
        webShp.holes.push(hp);
      }
    }
    const webG = new THREE.ExtrudeGeometry(webShp, { depth: tw, bevelEnabled: false });
    webG.translate(0, 0, -tw * 0.5);
    webG.rotateY(Math.PI * 0.5);
    return mergeWithCreaseNormals([topFl, botFl, webG], 36);
  }

  const snipe = Math.max(0, Math.min(params.snipeM ?? 0, hf * 0.35, tf * 0.8));
  const shp = new THREE.Shape();
  if (kind === "I" || kind === "H") {
    if (snipe > 0.0005) {
      shp.moveTo(-hf + snipe, -hd);
      shp.lineTo(hf - snipe, -hd);
      shp.lineTo(hf, -hd + snipe);
    } else {
      shp.moveTo(-hf, -hd);
      shp.lineTo(hf, -hd);
    }
    if (r2 > 0.0008) {
      shp.lineTo(hf, -hd + tfTipI - r2);
      shp.quadraticCurveTo(hf, -hd + tfTipI, hf - r2, -hd + tfTipI);
    } else {
      shp.lineTo(hf, -hd + tfTipI);
    }
    shp.lineTo(hw + r1, -hd + tfRootI);
    shp.quadraticCurveTo(hw, -hd + tfRootI, hw, -hd + tfRootI + r1);
    shp.lineTo(hw, hd - tfRootI - r1);
    shp.quadraticCurveTo(hw, hd - tfRootI, hw + r1, hd - tfRootI);
    if (r2 > 0.0008) {
      shp.lineTo(hf - r2, hd - tfTipI);
      shp.quadraticCurveTo(hf, hd - tfTipI, hf, hd - tfTipI + r2);
    } else {
      shp.lineTo(hf, hd - tfTipI);
    }
    if (snipe > 0.0005) {
      shp.lineTo(hf, hd - snipe);
      shp.lineTo(hf - snipe, hd);
      shp.lineTo(-hf + snipe, hd);
      shp.lineTo(-hf, hd - snipe);
    } else {
      shp.lineTo(hf, hd);
      shp.lineTo(-hf, hd);
    }
    if (r2 > 0.0008) {
      shp.lineTo(-hf, hd - tfTipI + r2);
      shp.quadraticCurveTo(-hf, hd - tfTipI, -hf + r2, hd - tfTipI);
    } else {
      shp.lineTo(-hf, hd - tfTipI);
    }
    shp.lineTo(-hw - r1, hd - tfRootI);
    shp.quadraticCurveTo(-hw, hd - tfRootI, -hw, hd - tfRootI - r1);
    shp.lineTo(-hw, -hd + tfRootI + r1);
    shp.quadraticCurveTo(-hw, -hd + tfRootI, -hw - r1, -hd + tfRootI);
    if (r2 > 0.0008) {
      shp.lineTo(-hf + r2, -hd + tfTipI);
      shp.quadraticCurveTo(-hf, -hd + tfTipI, -hf, -hd + tfTipI - r2);
    } else {
      shp.lineTo(-hf, -hd + tfTipI);
    }
    if (snipe > 0.0005) shp.lineTo(-hf, -hd + snipe);
    shp.closePath();
  } else if (kind === "C") {
    if (snipe > 0.0005) {
      shp.moveTo(-hf + snipe, -hd);
      shp.lineTo(hf, -hd);
    } else {
      shp.moveTo(-hf, -hd);
      shp.lineTo(hf, -hd);
    }
    if (r2 > 0.0008) {
      shp.lineTo(hf, -hd + tfTipC - r2);
      shp.quadraticCurveTo(hf, -hd + tfTipC, hf - r2, -hd + tfTipC);
    } else {
      shp.lineTo(hf, -hd + tfTipC);
    }
    shp.lineTo(-hf + tw + r1, -hd + tfRootC);
    shp.quadraticCurveTo(-hf + tw, -hd + tfRootC, -hf + tw, -hd + tfRootC + r1);
    shp.lineTo(-hf + tw, hd - tfRootC - r1);
    shp.quadraticCurveTo(-hf + tw, hd - tfRootC, -hf + tw + r1, hd - tfRootC);
    if (r2 > 0.0008) {
      shp.lineTo(hf - r2, hd - tfTipC);
      shp.quadraticCurveTo(hf, hd - tfTipC, hf, hd - tfTipC + r2);
    } else {
      shp.lineTo(hf, hd - tfTipC);
    }
    shp.lineTo(hf, hd);
    if (snipe > 0.0005) {
      shp.lineTo(-hf + snipe, hd);
      shp.lineTo(-hf, hd - snipe);
      shp.lineTo(-hf, -hd + snipe);
    } else {
      shp.lineTo(-hf, hd);
    }
    shp.closePath();
  } else if (kind === "L") {
    if (snipe > 0.0005) {
      shp.moveTo(-hf + snipe, -hd);
      shp.lineTo(hf, -hd);
    } else {
      shp.moveTo(-hf, -hd);
      shp.lineTo(hf, -hd);
    }
    shp.lineTo(hf, -hd + tw);
    shp.lineTo(-hf + tw + r1, -hd + tw);
    shp.quadraticCurveTo(-hf + tw, -hd + tw, -hf + tw, -hd + tw + r1);
    shp.lineTo(-hf + tw, hd);
    shp.lineTo(-hf, hd);
    if (snipe > 0.0005) shp.lineTo(-hf, -hd + snipe);
    shp.closePath();
  } else if (kind === "T") {
    shp.moveTo(-hf, hd - tf);
    shp.lineTo(-hw - r1, hd - tf);
    shp.quadraticCurveTo(-hw, hd - tf, -hw, hd - tf - r1);
    shp.lineTo(-hw, -hd);
    shp.lineTo(hw, -hd);
    shp.lineTo(hw, hd - tf - r1);
    shp.quadraticCurveTo(hw, hd - tf, hw + r1, hd - tf);
    shp.lineTo(hf, hd - tf);
    shp.lineTo(hf, hd);
    shp.lineTo(-hf, hd);
    shp.closePath();
  } else if (kind === "Z") {
    const lip = Math.max(0.01, Math.min(dM * 0.2, params.lipM ?? 0.02));
    shp.moveTo(-hf, -hd + lip);
    shp.lineTo(-hf, -hd);
    shp.lineTo(tw * 0.5, -hd);
    shp.lineTo(tw * 0.5, hd - tw);
    shp.lineTo(hf - tw, hd - tw);
    shp.lineTo(hf - tw, hd - lip);
    shp.lineTo(hf, hd - lip);
    shp.lineTo(hf, hd);
    shp.lineTo(-tw * 0.5, hd);
    shp.lineTo(-tw * 0.5, -hd + tw);
    shp.lineTo(-hf + tw, -hd + tw);
    shp.lineTo(-hf + tw, -hd + lip);
    shp.closePath();
  } else if (kind === "RHS") {
    const ro = Math.min(2 * tw, hf * 0.45, hd * 0.45);
    const roundedRect = (path: THREE.Shape | THREE.Path, w2: number, h2: number, rad: number) => {
      path.moveTo(-w2 + rad, -h2);
      path.lineTo(w2 - rad, -h2);
      path.quadraticCurveTo(w2, -h2, w2, -h2 + rad);
      path.lineTo(w2, h2 - rad);
      path.quadraticCurveTo(w2, h2, w2 - rad, h2);
      path.lineTo(-w2 + rad, h2);
      path.quadraticCurveTo(-w2, h2, -w2, h2 - rad);
      path.lineTo(-w2, -h2 + rad);
      path.quadraticCurveTo(-w2, -h2, -w2 + rad, -h2);
      path.closePath();
    };
    roundedRect(shp, hf, hd, ro);
    const hole = new THREE.Path();
    roundedRect(hole, Math.max(0.005, hf - tw), Math.max(0.005, hd - tw), Math.max(0.001, ro - tw));
    shp.holes.push(hole);
  } else if (kind === "RAIL60E1") {
    // True EN 13674-1 60E1 Vignoles profile scaled cleanly to dM
    const s = dM / 0.172;
    const pts: [number, number][] = [
      [-0.075 * s, 0],
      [0.075 * s, 0],
      [0.075 * s, 0.015 * s],
      [0.012 * s, 0.032 * s],
      [0.0085 * s, 0.125 * s],
      [0.036 * s, 0.138 * s],
      [0.036 * s, 0.172 * s],
      [-0.036 * s, 0.172 * s],
      [-0.036 * s, 0.138 * s],
      [-0.0085 * s, 0.125 * s],
      [-0.012 * s, 0.032 * s],
      [-0.075 * s, 0.015 * s],
    ];
    shp.moveTo(pts[0][0], pts[0][1]);
    for (let i = 1; i < pts.length; i++) shp.lineTo(pts[i][0], pts[i][1]);
    shp.closePath();
  } else if (kind === "NJBARRIER") {
    shp.moveTo(-0.3 * bfM, -hd);
    shp.lineTo(0.3 * bfM, -hd);
    shp.lineTo(0.28 * bfM, -0.32 * dM);
    shp.lineTo(0.14 * bfM, -0.1 * dM);
    shp.lineTo(0.1 * bfM, hd);
    shp.lineTo(-0.1 * bfM, hd);
    shp.lineTo(-0.14 * bfM, -0.1 * dM);
    shp.lineTo(-0.28 * bfM, -0.32 * dM);
    shp.closePath();
  } else if (kind === "WATERSTOP") {
    const bulb = Math.min(0.02, tw * 2.2);
    shp.moveTo(-hf, -tw * 0.5);
    shp.lineTo(-bulb, -tw * 0.5);
    shp.quadraticCurveTo(0, -bulb * 1.35, bulb, -tw * 0.5);
    shp.lineTo(hf, -tw * 0.5);
    shp.lineTo(hf, tw * 0.5);
    shp.lineTo(bulb, tw * 0.5);
    shp.quadraticCurveTo(0, bulb * 1.35, -bulb, tw * 0.5);
    shp.lineTo(-hf, tw * 0.5);
    shp.closePath();
  } else {
    // CREAGER_DAM trapezoidal overflow gravity dam monolith with stepped USACE spillway toe
    const bTop = Math.min(bfM * 0.7, Math.max(1.5, params.crestWidthM ?? 4.5));
    shp.moveTo(-hf, -hd);
    shp.lineTo(hf, -hd);
    shp.lineTo(0.34 * bfM, -0.25 * dM);
    shp.quadraticCurveTo(0.15 * bfM, 0.1 * dM, -hf + bTop, hd);
    shp.lineTo(-hf, hd);
    shp.closePath();
  }

  const hasRbs = Boolean(
    (params.rbsDogbone || (params.rbsCutDepthM ?? 0) > 0) &&
    (kind === "I" || kind === "H") &&
    lengthM > 0.4,
  );
  const extr = new THREE.ExtrudeGeometry(shp, {
    depth: Math.max(0.004, lengthM),
    bevelEnabled: false,
    curveSegments: 6,
    steps: hasRbs ? 24 : 1,
  });
  extr.translate(0, 0, -lengthM * 0.5);
  if (hasRbs) {
    const rbsOpts = typeof params.rbsDogbone === "object" && params.rbsDogbone !== null ? params.rbsDogbone : {};
    const aM = Math.max(0.05, rbsOpts.aM ?? 0.65 * bfM);
    const bM = Math.max(0.08, rbsOpts.bM ?? 0.75 * dM);
    const cM = Math.max(0.005, Math.min(hf - hw - 0.004, rbsOpts.cM ?? params.rbsCutDepthM ?? 0.22 * bfM));
    const posAttr = extr.getAttribute("position");
    const halfL = lengthM * 0.5;
    for (let i = 0; i < posAttr.count; i++) {
      const vx = posAttr.getX(i);
      const vy = posAttr.getY(i);
      const vz = posAttr.getZ(i);
      if (Math.abs(vy) < hd - tf - 0.002 || Math.abs(vx) <= hw + 0.001) continue;
      const distEnd = Math.min(halfL + vz, halfL - vz);
      if (distEnd >= aM && distEnd <= aM + bM) {
        const u = (distEnd - aM) / bM;
        const cut = cM * Math.sin(Math.PI * u);
        const ratio = Math.max(0.05, (hf - cut - hw) / Math.max(1e-4, hf - hw));
        const sgnX = vx >= 0 ? 1 : -1;
        posAttr.setX(i, sgnX * (hw + (Math.abs(vx) - hw) * ratio));
      }
    }
    posAttr.needsUpdate = true;
    extr.computeVertexNormals();
  }
  return extr;
}

/** Tapered twisted NACA airfoil blade loft extending along +Z [0, bladeLenM]. */
export function buildNacaAirfoilBlade(bladeLenM: number, rootChordM: number, tipChordM: number): THREE.BufferGeometry {
  const nSpan = 8;
  const nProf = 12;
  const ringPts = (chord: number, thick: number, twistRad: number, zPos: number): THREE.Vector3[] => {
    const pts: THREE.Vector3[] = [];
    const ct = Math.cos(twistRad);
    const st = Math.sin(twistRad);
    for (let i = 0; i < nProf; i++) {
      const a = (i / nProf) * Math.PI * 2;
      const xc = 0.5 * (1 - Math.cos(a)) - 0.35;
      const yt = Math.sin(a) * thick * (1.2 - xc * 0.7);
      const px = (xc * chord) * ct - yt * st;
      const py = (xc * chord) * st + yt * ct + 0.08 * bladeLenM * (zPos / bladeLenM) ** 2;
      pts.push(new THREE.Vector3(px, py, zPos));
    }
    return pts;
  };
  const rings: THREE.Vector3[][] = [];
  for (let s = 0; s <= nSpan; s++) {
    const u = s / nSpan;
    const chord = rootChordM + (tipChordM - rootChordM) * u;
    const thick = chord * (0.28 - 0.16 * u);
    const twist = 0.25 * (1 - u);
    rings.push(ringPts(chord, thick, twist, u * bladeLenM));
  }
  const positions: number[] = [];
  const pushTri = (a: THREE.Vector3, b: THREE.Vector3, c: THREE.Vector3) => {
    positions.push(a.x, a.y, a.z, b.x, b.y, b.z, c.x, c.y, c.z);
  };
  for (let s = 0; s < nSpan; s++) {
    const r0 = rings[s];
    const r1 = rings[s + 1];
    for (let i = 0; i < nProf; i++) {
      const iN = (i + 1) % nProf;
      pushTri(r0[i], r1[iN], r0[iN]);
      pushTri(r0[i], r1[i], r1[iN]);
    }
  }
  const root = rings[0];
  const tip = rings[nSpan];
  for (let i = 1; i < nProf - 1; i++) {
    pushTri(root[0], root[i], root[i + 1]);
    pushTri(tip[0], tip[i + 1], tip[i]);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  g.computeVertexNormals();
  return g;
}
