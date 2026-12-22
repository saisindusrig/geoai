import * as THREE from "three";

type Vec3 = [number, number, number];

function chamferedRectRing(w: number, d: number, c: number): [number, number][] {
  const hw = w * 0.5;
  const hd = d * 0.5;
  const k = Math.min(c, hw * 0.45, hd * 0.45);
  return [
    [-hw + k, -hd],
    [hw - k, -hd],
    [hw, -hd + k],
    [hw, hd - k],
    [hw - k, hd],
    [-hw + k, hd],
    [-hw, hd - k],
    [-hw, -hd + k],
  ];
}

function addPlanarUVs(geo: THREE.BufferGeometry) {
  const pos = geo.attributes.position;
  const uvs = new Float32Array(pos.count * 2);
  for (let i = 0; i < pos.count; i++) {
    const x = pos.getX(i);
    const y = pos.getY(i);
    const z = pos.getZ(i);
    uvs[i * 2] = (x + z) * 0.65;
    uvs[i * 2 + 1] = y * 0.65;
  }
  geo.setAttribute("uv", new THREE.BufferAttribute(uvs, 2));
}

/**
 * Continuous lofted chamfered-octagonal concrete pylon leg.
 * Replaces stacked flat box beams with smooth tapered architectural formwork.
 */
export function buildChamferedPylonLegGeometry(
  stations: { center: Vec3; width: number; depth: number; chamfer?: number }[],
): THREE.BufferGeometry {
  const positions: number[] = [];
  const uvs: number[] = [];
  const indices: number[] = [];
  const sides = 8;

  for (let s = 0; s < stations.length; s++) {
    const st = stations[s];
    const ring = chamferedRectRing(st.width, st.depth, st.chamfer ?? Math.min(st.width, st.depth) * 0.22);
    const vCoord = s / Math.max(1, stations.length - 1);
    for (let i = 0; i < sides; i++) {
      const [ox, oz] = ring[i];
      positions.push(st.center[0] + ox, st.center[1], st.center[2] + oz);
      uvs.push(i / sides, vCoord * 3);
    }
  }

  for (let s = 0; s < stations.length - 1; s++) {
    const rowA = s * sides;
    const rowB = (s + 1) * sides;
    for (let i = 0; i < sides; i++) {
      const j = (i + 1) % sides;
      const a = rowA + i;
      const b = rowA + j;
      const c = rowB + j;
      const d = rowB + i;
      indices.push(a, c, b, a, d, c);
    }
  }

  // Bottom and top caps
  const botCenterIdx = positions.length / 3;
  const bot = stations[0].center;
  positions.push(bot[0], bot[1], bot[2]);
  uvs.push(0.5, 0.5);
  for (let i = 0; i < sides; i++) {
    const j = (i + 1) % sides;
    indices.push(botCenterIdx, i, j);
  }

  const topCenterIdx = positions.length / 3;
  const top = stations[stations.length - 1].center;
  const topRow = (stations.length - 1) * sides;
  positions.push(top[0], top[1], top[2]);
  uvs.push(0.5, 0.5);
  for (let i = 0; i < sides; i++) {
    const j = (i + 1) % sides;
    indices.push(topCenterIdx, topRow + j, topRow + i);
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  geo.setAttribute("uv", new THREE.Float32BufferAttribute(uvs, 2));
  geo.setIndex(indices);
  geo.computeVertexNormals();
  return geo;
}

/**
 * Arched-soffit portal crossbeam spanning along Z between twin pylon legs.
 * Extruded along X with beveled edges for crisp architectural light catch.
 */
export function buildArchedPortalBeamGeometry(
  spanZ: number,
  edgeHeight: number,
  crownThickness: number,
  depthX: number,
): THREE.BufferGeometry {
  const hz = spanZ * 0.5;
  const shape = new THREE.Shape();
  shape.moveTo(-hz, edgeHeight * 0.5);
  shape.lineTo(hz, edgeHeight * 0.5);
  shape.lineTo(hz, -edgeHeight * 0.5);
  shape.quadraticCurveTo(0, edgeHeight * 0.5 - crownThickness * 0.25, -hz, -edgeHeight * 0.5);
  shape.closePath();

  const geo = new THREE.ExtrudeGeometry(shape, {
    depth: depthX,
    bevelEnabled: true,
    bevelSize: 0.025,
    bevelThickness: 0.025,
    bevelSegments: 2,
    curveSegments: 16,
  });
  geo.rotateY(Math.PI / 2);
  geo.translate(-depthX * 0.5, 0, 0);
  addPlanarUVs(geo);
  geo.computeVertexNormals();
  return geo;
}

/**
 * Tapered-soffit cantilevered hammerhead pier cap spanning along Z.
 */
export function buildHammerheadPierCapGeometry(
  spanZ: number,
  centerH: number,
  endH: number,
  depthX: number,
): THREE.BufferGeometry {
  const hz = spanZ * 0.5;
  const top = centerH * 0.5;
  const coreZ = hz * 0.42;
  const shape = new THREE.Shape();
  shape.moveTo(-hz, top);
  shape.lineTo(hz, top);
  shape.lineTo(hz, top - endH);
  shape.quadraticCurveTo(hz * 0.6, top - endH - (centerH - endH) * 0.3, coreZ, -top);
  shape.lineTo(-coreZ, -top);
  shape.quadraticCurveTo(-hz * 0.6, top - endH - (centerH - endH) * 0.3, -hz, top - endH);
  shape.closePath();

  const geo = new THREE.ExtrudeGeometry(shape, {
    depth: depthX,
    bevelEnabled: true,
    bevelSize: 0.022,
    bevelThickness: 0.022,
    bevelSegments: 2,
    curveSegments: 12,
  });
  geo.rotateY(Math.PI / 2);
  geo.translate(-depthX * 0.5, 0, 0);
  addPlanarUVs(geo);
  geo.computeVertexNormals();
  return geo;
}

/**
 * Chamfered concrete footing / pile-cap block centered at origin.
 */
export function buildChamferedBlockGeometry(
  widthX: number,
  heightY: number,
  depthZ: number,
  chamfer = 0.06,
): THREE.BufferGeometry {
  const k = Math.min(chamfer, widthX * 0.18, depthZ * 0.18);
  const pts = chamferedRectRing(widthX, depthZ, k);
  const shape = new THREE.Shape();
  shape.moveTo(pts[0][0], pts[0][1]);
  for (let i = 1; i < pts.length; i++) shape.lineTo(pts[i][0], pts[i][1]);
  shape.closePath();

  const geo = new THREE.ExtrudeGeometry(shape, {
    depth: Math.max(0.02, heightY - 0.03),
    bevelEnabled: true,
    bevelSize: Math.min(0.025, k * 0.45),
    bevelThickness: 0.015,
    bevelSegments: 2,
  });
  geo.rotateX(-Math.PI / 2);
  geo.translate(0, -heightY * 0.5 + 0.015, 0);
  addPlanarUVs(geo);
  geo.computeVertexNormals();
  return geo;
}

/**
 * Sloped earth-retaining concrete abutment wingwall aligned along X.
 */
export function buildSlopedWingwallGeometry(
  dir: 1 | -1,
  lengthX: number,
  hNear: number,
  hFar: number,
  thicknessZ: number,
): THREE.BufferGeometry {
  const shape = new THREE.Shape();
  shape.moveTo(0, -hNear * 0.5);
  shape.lineTo(dir * lengthX, -hNear * 0.5);
  shape.lineTo(dir * lengthX, -hNear * 0.5 + hFar);
  shape.lineTo(dir * lengthX * 0.16, hNear * 0.5);
  shape.lineTo(0, hNear * 0.5);
  shape.closePath();

  const geo = new THREE.ExtrudeGeometry(shape, {
    depth: thicknessZ,
    bevelEnabled: true,
    bevelSize: 0.018,
    bevelThickness: 0.018,
    bevelSegments: 2,
  });
  geo.translate(0, 0, -thicknessZ * 0.5);
  addPlanarUVs(geo);
  geo.computeVertexNormals();
  return geo;
}

/**
 * Hydrodynamic rounded-bullnose spillway pier (stadium/teardrop plan extruded along Y).
 */
export function buildBullnosePierGeometry(
  widthX: number,
  lengthZ: number,
  heightY: number,
): THREE.BufferGeometry {
  const r = widthX * 0.5;
  const body = Math.max(0.1, lengthZ - widthX);
  const shape = new THREE.Shape();
  shape.absarc(0, body * 0.5, r, 0, Math.PI, false);
  shape.absarc(0, -body * 0.5, r, Math.PI, Math.PI * 2, false);
  shape.closePath();

  const geo = new THREE.ExtrudeGeometry(shape, {
    depth: Math.max(0.05, heightY - 0.04),
    bevelEnabled: true,
    bevelSize: 0.02,
    bevelThickness: 0.02,
    bevelSegments: 2,
    curveSegments: 14,
  });
  geo.rotateX(-Math.PI / 2);
  geo.translate(0, -heightY * 0.5 + 0.02, 0);
  addPlanarUVs(geo);
  geo.computeVertexNormals();
  return geo;
}

/**
 * Hydrodynamic pointed-prow river cutwater pedestal (tapered hexagonal prow/stern).
 */
export function buildCutwaterPedestalGeometry(
  widthX: number,
  lengthZ: number,
  heightY: number,
): THREE.BufferGeometry {
  const hw = widthX * 0.5;
  const hb = lengthZ * 0.34;
  const tip = lengthZ * 0.56;
  const shape = new THREE.Shape();
  shape.moveTo(0, -tip);
  shape.lineTo(hw, -hb);
  shape.lineTo(hw, hb);
  shape.lineTo(0, tip);
  shape.lineTo(-hw, hb);
  shape.lineTo(-hw, -hb);
  shape.closePath();

  const geo = new THREE.ExtrudeGeometry(shape, {
    depth: Math.max(0.06, heightY - 0.03),
    bevelEnabled: true,
    bevelSize: 0.024,
    bevelThickness: 0.018,
    bevelSegments: 2,
  });
  geo.rotateX(-Math.PI / 2);
  geo.translate(0, -heightY * 0.5 + 0.015, 0);
  addPlanarUVs(geo);
  geo.computeVertexNormals();
  return geo;
}

/**
 * Sculpted concrete bridge abutment with battered front breastwall, recessed bearing seat,
 * vertical backwall, and chamfered overhang coping. Aligned in X with `dir` pointing toward the earth embankment.
 */
export function buildSculptedAbutmentGeometry(
  dir: 1 | -1,
  heightY: number,
  widthZ: number,
  depthX = 0.92,
): THREE.BufferGeometry {
  const h = Math.max(0.55, heightY);
  const s = dir;
  const shape = new THREE.Shape();
  // Bottom foundation heel -> battered front breastwall -> bearing seat ledge -> backwall -> coping overhang -> embankment heel
  shape.moveTo(s * -depthX * 0.62, -h * 0.5);
  shape.lineTo(s * -depthX * 0.38, h * 0.14);
  shape.lineTo(s * -depthX * 0.08, h * 0.14);
  shape.lineTo(s * -depthX * 0.08, h * 0.44);
  shape.lineTo(s * 0.02, h * 0.5);
  shape.lineTo(s * depthX * 0.58, h * 0.5);
  shape.lineTo(s * depthX * 0.58, -h * 0.5);
  shape.closePath();

  const geo = new THREE.ExtrudeGeometry(shape, {
    depth: widthZ,
    bevelEnabled: true,
    bevelSize: 0.022,
    bevelThickness: 0.022,
    bevelSegments: 2,
  });
  geo.translate(0, 0, -widthZ * 0.5);
  addPlanarUVs(geo);
  geo.computeVertexNormals();
  return geo;
}

/**
 * Continuous swept closed 2D cross-section [dz, dy] along X following yFn(x) and zFn(x).
 * Produces seamless architectural barriers, wind fairings, arch ribs, and deck slabs with zero box seams.
 */
export function buildSweptClosedProfileGeometry(
  rawProfile: [number, number][],
  xStart: number,
  xEnd: number,
  segs: number,
  yFn: (x: number) => number,
  zFn: (x: number) => number,
): THREE.BufferGeometry {
  let area = 0;
  for (let i = 0; i < rawProfile.length; i++) {
    const [z0, y0] = rawProfile[i];
    const [z1, y1] = rawProfile[(i + 1) % rawProfile.length];
    area += z0 * y1 - z1 * y0;
  }
  const profile = area < 0 ? [...rawProfile].reverse() : rawProfile;
  const ring = profile.length;
  const positions: number[] = [];
  const uvs: number[] = [];
  const indices: number[] = [];

  for (let i = 0; i <= segs; i++) {
    const u = i / segs;
    const x = xStart + u * (xEnd - xStart);
    const y0 = yFn(x);
    const z0 = zFn(x);
    for (let j = 0; j < ring; j++) {
      const [dz, dy] = profile[j];
      positions.push(x, y0 + dy, z0 + dz);
      uvs.push(u * 8, j / ring);
    }
  }

  for (let i = 0; i < segs; i++) {
    const aRow = i * ring;
    const bRow = (i + 1) * ring;
    for (let j = 0; j < ring; j++) {
      const next = (j + 1) % ring;
      const a = aRow + j;
      const b = bRow + j;
      const c = bRow + next;
      const d = aRow + next;
      indices.push(a, b, d, b, c, d);
    }
  }

  const addCap = (ringIdx: number, flip: boolean) => {
    const shape = new THREE.Shape();
    shape.moveTo(profile[0][0], profile[0][1]);
    for (let j = 1; j < ring; j++) shape.lineTo(profile[j][0], profile[j][1]);
    shape.closePath();
    const capGeo = new THREE.ShapeGeometry(shape);
    const cPos = capGeo.attributes.position;
    const cIdx = capGeo.index;
    const x = ringIdx === 0 ? xStart : xEnd;
    const y0 = yFn(x);
    const z0 = zFn(x);
    const baseV = positions.length / 3;
    for (let k = 0; k < cPos.count; k++) {
      positions.push(x, y0 + cPos.getY(k), z0 + cPos.getX(k));
      uvs.push(0.5, 0.5);
    }
    if (cIdx) {
      for (let k = 0; k < cIdx.count; k += 3) {
        const i0 = baseV + cIdx.getX(k);
        const i1 = baseV + cIdx.getX(k + 1);
        const i2 = baseV + cIdx.getX(k + 2);
        indices.push(...(flip ? [i0, i2, i1] : [i0, i1, i2]));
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

/** Authentic sloped-face New-Jersey concrete crash barrier profile [dz, dy]. */
export function newJerseyBarrierProfile(centerZ: number, height = 0.135, baseW = 0.085, topW = 0.032): [number, number][] {
  const hb = baseW * 0.5;
  const ht = topW * 0.5;
  return [
    [centerZ - hb, 0.0],
    [centerZ + hb, 0.0],
    [centerZ + hb, height * 0.18],
    [centerZ + ht * 1.45, height * 0.44],
    [centerZ + ht, height],
    [centerZ - ht, height],
    [centerZ - ht * 1.45, height * 0.44],
    [centerZ - hb, height * 0.18],
  ];
}

/** Aerodynamic curved triangular deck-edge wind-nose fairing profile [dz, dy]. */
export function deckWindFairingProfile(side: 1 | -1): [number, number][] {
  return [
    [side * 0.64, 0.0],
    [side * 0.78, -0.045],
    [side * 0.63, -0.095],
    [side * 0.58, -0.035],
  ];
}

/**
 * Chamfered concrete twin-cradle Y-saddle pier hugging two cylindrical pipes (z1/r1 and z2/r2).
 */
export function buildCurvedPipeSaddleGeometry(
  heightY: number,
  thicknessX: number,
  z1 = -0.22,
  r1 = 0.135,
  z2 = 0.22,
  r2 = 0.165,
): THREE.BufferGeometry {
  const baseHalfZ = 0.46;
  const topHalfZ = 0.48;
  const shape = new THREE.Shape();
  shape.moveTo(-baseHalfZ, -heightY);
  shape.lineTo(baseHalfZ, -heightY);
  shape.lineTo(topHalfZ, 0.02);
  // Concave circular seat for right pipe (+0.22)
  for (let i = 0; i <= 8; i++) {
    const ang = -Math.PI * 0.1 + (i / 8) * (-Math.PI * 0.8);
    shape.lineTo(z2 + Math.cos(ang) * r2, 0.0 + Math.sin(ang) * r2);
  }
  shape.lineTo(0.0, -0.06);
  // Concave circular seat for left pipe (-0.22)
  for (let i = 0; i <= 8; i++) {
    const ang = -Math.PI * 0.1 + (i / 8) * (-Math.PI * 0.8);
    shape.lineTo(z1 + Math.cos(ang) * r1, 0.0 + Math.sin(ang) * r1);
  }
  shape.lineTo(-topHalfZ, 0.02);
  shape.closePath();

  const geo = new THREE.ExtrudeGeometry(shape, {
    depth: thicknessX,
    bevelEnabled: true,
    bevelSize: 0.014,
    bevelThickness: 0.014,
    bevelSegments: 2,
    curveSegments: 10,
  });
  geo.rotateY(-Math.PI / 2);
  geo.translate(thicknessX * 0.5, 0, 0);
  addPlanarUVs(geo);
  geo.computeVertexNormals();
  return geo;
}

/**
 * Curved barrel-roof hydroelectric powerhouse block with recessed arched tailrace draft portals.
 */
export function buildCurvedPowerhouseGeometry(widthX = 1.9, heightY = 0.72, depthZ = 0.96): THREE.BufferGeometry {
  const hz = depthZ * 0.5;
  const shape = new THREE.Shape();
  shape.moveTo(-hz, 0);
  shape.lineTo(hz, 0);
  shape.lineTo(hz, heightY * 0.76);
  shape.quadraticCurveTo(0, heightY * 1.12, -hz, heightY * 0.76);
  shape.closePath();

  const geo = new THREE.ExtrudeGeometry(shape, {
    depth: widthX,
    bevelEnabled: true,
    bevelSize: 0.022,
    bevelThickness: 0.022,
    bevelSegments: 2,
    curveSegments: 16,
  });
  geo.rotateY(Math.PI / 2);
  geo.translate(-widthX * 0.5, 0, 0);
  addPlanarUVs(geo);
  geo.computeVertexNormals();
  return geo;
}

