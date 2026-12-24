import * as THREE from "three";
export type AnalysisClip = {
  mode: "off" | "horizontal" | "vertical" | "oblique" | "box" | "terrain";
  value: number;
  size: number;
  azimuthDeg?: number;
  pitchDeg?: number;
  flipped?: boolean;
};
export type SectionClipLine = { pxEnu: number; pyEnu: number; nxEnu: number; nyEnu: number; active: boolean };
export type NamedSectionPlane = {
  id: string;
  label: string;
  pxEnu: number;
  pyEnu: number;
  pzEnu: number;
  nxEnu: number;
  nyEnu: number;
  nzEnu: number;
  pathPointsEnu?: [number, number][];
  flipped: boolean;
  active: boolean;
};

/**
 * Compute an ENU Z-up unit normal vector from azimuth (0..360 deg) and
 * pitch (-85..85 deg tilt from vertical; 0 => horizontal normal / vertical cut).
 */
export function obliqueNormalEnu(
  azimuthDeg = 0,
  pitchDeg = 0,
  flipped = false,
): THREE.Vector3 {
  const az = THREE.MathUtils.degToRad(Number.isFinite(azimuthDeg) ? azimuthDeg : 0);
  const clampedPitch = Math.max(-85, Math.min(85, Number.isFinite(pitchDeg) ? pitchDeg : 0));
  const pitch = THREE.MathUtils.degToRad(clampedPitch);
  const nx = Math.cos(pitch) * Math.cos(az);
  const ny = Math.cos(pitch) * Math.sin(az);
  const nz = Math.sin(pitch);
  const normal = new THREE.Vector3(nx, ny, nz);
  if (normal.lengthSq() > 1e-12) {
    normal.normalize();
  } else {
    normal.set(1, 0, 0);
  }
  if (flipped) normal.negate();
  return normal;
}

/**
 * Convert an ENU Z-up 2D plan section cut line (point + normal) into a Three.js
 * world-space Plane accounting for the root `-Math.PI / 2` X-rotation
 * (`ENU (x, y, z) -> Three.js (x, z, -y)`).
 */
export function sectionLineToThreePlane(
  pxEnu: number,
  pyEnu: number,
  nxEnu: number,
  nyEnu: number,
): THREE.Plane {
  const normal = new THREE.Vector3(nxEnu, 0, -nyEnu);
  if (normal.lengthSq() > 0) {
    normal.normalize();
  }
  const point = new THREE.Vector3(pxEnu, 0, -pyEnu);
  return new THREE.Plane().setFromNormalAndCoplanarPoint(normal, point);
}

/**
 * Convert a NamedSectionPlane (in ENU Z-up coordinates) into a Three.js
 * world-space Plane accounting for the `-Math.PI / 2` X-rotation.
 */
export function namedSectionToThreePlane(sec: NamedSectionPlane): THREE.Plane {
  const sign = sec.flipped ? -1 : 1;
  const normal = new THREE.Vector3(sec.nxEnu * sign, sec.nzEnu * sign, -sec.nyEnu * sign);
  if (normal.lengthSq() > 1e-12) {
    normal.normalize();
  } else {
    normal.set(1, 0, 0);
  }
  const point = new THREE.Vector3(sec.pxEnu, sec.pzEnu, -sec.pyEnu);
  return new THREE.Plane().setFromNormalAndCoplanarPoint(normal, point);
}

/**
 * Convert a NamedSectionPlane (in ENU Z-up coordinates) into a CesiumJS
 * ClippingPlane in the local ENU frame.
 */
export function namedSectionToCesiumPlane(
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  Cesium: any,
  sec: NamedSectionPlane,
) {
  const sign = sec.flipped ? -1 : 1;
  const rawNormal = new Cesium.Cartesian3(
    sec.nxEnu * sign,
    sec.nyEnu * sign,
    sec.nzEnu * sign,
  );
  const mag = Cesium.Cartesian3.magnitude(rawNormal);
  const normal =
    mag > 1e-12
      ? Cesium.Cartesian3.divideByScalar(rawNormal, mag, new Cesium.Cartesian3())
      : new Cesium.Cartesian3(1, 0, 0);
  const point = new Cesium.Cartesian3(sec.pxEnu, sec.pyEnu, sec.pzEnu);
  return Cesium.ClippingPlane.fromPlane(Cesium.Plane.fromPointNormal(point, normal));
}

export function computeCesiumSectionPlanes(
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  Cesium: any,
  clip: AnalysisClip | undefined,
  sectionClipLine: SectionClipLine | null | undefined,
  namedSectionPlanes: NamedSectionPlane[] | undefined,
  boundsCenter: [number, number, number] = [0, 0, 0],
) {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const planes: any[] = [];
  if (clip && clip.mode !== "off" && clip.mode !== "terrain") {
    if (clip.mode === "horizontal") {
      const sign = clip.flipped ? -1 : 1;
      planes.push(
        Cesium.ClippingPlane.fromPlane(
          Cesium.Plane.fromPointNormal(
            new Cesium.Cartesian3(boundsCenter[0], boundsCenter[1], clip.value),
            new Cesium.Cartesian3(0, 0, sign),
          ),
        ),
      );
    } else if (clip.mode === "vertical") {
      const sign = clip.flipped ? -1 : 1;
      planes.push(
        Cesium.ClippingPlane.fromPlane(
          Cesium.Plane.fromPointNormal(
            new Cesium.Cartesian3(clip.value, boundsCenter[1], boundsCenter[2]),
            new Cesium.Cartesian3(sign, 0, 0),
          ),
        ),
      );
    } else if (clip.mode === "oblique") {
      const dir = obliqueNormalEnu(clip.azimuthDeg ?? 0, clip.pitchDeg ?? 0, false);
      const pt = new Cesium.Cartesian3(
        boundsCenter[0] + dir.x * clip.value,
        boundsCenter[1] + dir.y * clip.value,
        boundsCenter[2] + dir.z * clip.value,
      );
      const n = clip.flipped
        ? new Cesium.Cartesian3(-dir.x, -dir.y, -dir.z)
        : new Cesium.Cartesian3(dir.x, dir.y, dir.z);
      planes.push(Cesium.ClippingPlane.fromPlane(Cesium.Plane.fromPointNormal(pt, n)));
    } else if (clip.mode === "box") {
      const half = clip.size / 2;
      planes.push(
        new Cesium.ClippingPlane(new Cesium.Cartesian3(1, 0, 0), half),
        new Cesium.ClippingPlane(new Cesium.Cartesian3(-1, 0, 0), half),
        new Cesium.ClippingPlane(new Cesium.Cartesian3(0, 1, 0), half),
        new Cesium.ClippingPlane(new Cesium.Cartesian3(0, -1, 0), half),
        new Cesium.ClippingPlane(new Cesium.Cartesian3(0, 0, 1), half),
        new Cesium.ClippingPlane(new Cesium.Cartesian3(0, 0, -1), half),
      );
    }
  }
  if (sectionClipLine?.active) {
    const rawN = new Cesium.Cartesian3(sectionClipLine.nxEnu, sectionClipLine.nyEnu, 0);
    const mag = Cesium.Cartesian3.magnitude(rawN);
    const n =
      mag > 1e-12
        ? Cesium.Cartesian3.divideByScalar(rawN, mag, new Cesium.Cartesian3())
        : new Cesium.Cartesian3(1, 0, 0);
    const pt = new Cesium.Cartesian3(sectionClipLine.pxEnu, sectionClipLine.pyEnu, 0);
    planes.push(Cesium.ClippingPlane.fromPlane(Cesium.Plane.fromPointNormal(pt, n)));
  }
  for (const sec of namedSectionPlanes ?? []) {
    if (sec.active) {
      planes.push(namedSectionToCesiumPlane(Cesium, sec));
    }
  }
  return planes;
}

/**
 * Convert an AnalysisClip into Three.js world-space clipping planes
 * accounting for ENU Z-up -> Three.js Y-up (`-Math.PI / 2` X-rotation).
 */
export function obliqueClipToThreePlanes(
  clip: AnalysisClip,
  boundsCenter: [number, number, number] = [0, 0, 0],
): THREE.Plane[] {
  if (clip.mode === "off" || clip.mode === "terrain") return [];
  if (clip.mode === "horizontal") {
    const sign = clip.flipped ? -1 : 1;
    const normal = new THREE.Vector3(0, sign, 0);
    const point = new THREE.Vector3(boundsCenter[0], clip.value, -boundsCenter[1]);
    return [new THREE.Plane().setFromNormalAndCoplanarPoint(normal, point)];
  }
  if (clip.mode === "vertical") {
    const sign = clip.flipped ? -1 : 1;
    const normal = new THREE.Vector3(sign, 0, 0);
    const point = new THREE.Vector3(clip.value, boundsCenter[2], -boundsCenter[1]);
    return [new THREE.Plane().setFromNormalAndCoplanarPoint(normal, point)];
  }
  if (clip.mode === "oblique") {
    const dirEnu = obliqueNormalEnu(clip.azimuthDeg ?? 0, clip.pitchDeg ?? 0, false);
    const ptEnu = new THREE.Vector3(boundsCenter[0], boundsCenter[1], boundsCenter[2]).addScaledVector(
      dirEnu,
      clip.value,
    );
    const normalEnu = clip.flipped ? dirEnu.clone().negate() : dirEnu;
    const normalThree = new THREE.Vector3(normalEnu.x, normalEnu.z, -normalEnu.y).normalize();
    const pointThree = new THREE.Vector3(ptEnu.x, ptEnu.z, -ptEnu.y);
    return [new THREE.Plane().setFromNormalAndCoplanarPoint(normalThree, pointThree)];
  }
  return [0, 1, 2].flatMap((index) => [
    new THREE.Plane(new THREE.Vector3().setComponent(index, 1), clip.size / 2),
    new THREE.Plane(new THREE.Vector3().setComponent(index, -1), clip.size / 2),
  ]);
}

export function clipPlanes(
  clip: AnalysisClip,
  boundsCenter: [number, number, number] = [0, 0, 0],
) {
  if (clip.mode === "off" || clip.mode === "terrain") return [];
  if (clip.mode === "horizontal") {
    const sign = clip.flipped ? -1 : 1;
    return [new THREE.Plane(new THREE.Vector3(0, 0, sign), -sign * clip.value)];
  }
  if (clip.mode === "vertical") {
    const sign = clip.flipped ? -1 : 1;
    return [new THREE.Plane(new THREE.Vector3(sign, 0, 0), -sign * clip.value)];
  }
  if (clip.mode === "oblique") {
    const dirEnu = obliqueNormalEnu(clip.azimuthDeg ?? 0, clip.pitchDeg ?? 0, false);
    const ptEnu = new THREE.Vector3(boundsCenter[0], boundsCenter[1], boundsCenter[2]).addScaledVector(
      dirEnu,
      clip.value,
    );
    const normal = clip.flipped ? dirEnu.clone().negate() : dirEnu;
    return [new THREE.Plane().setFromNormalAndCoplanarPoint(normal, ptEnu)];
  }
  return [0, 1, 2].flatMap((index) => [
    new THREE.Plane(new THREE.Vector3().setComponent(index, 1), clip.size / 2),
    new THREE.Plane(new THREE.Vector3().setComponent(index, -1), clip.size / 2),
  ]);
}
/** Clip triangles in document coordinates, leaving the source document untouched. */
export function clipGeometry(source:THREE.BufferGeometry,matrix:THREE.Matrix4,planes:THREE.Plane[]) {
  const geometry=source.index ? source.toNonIndexed() : source.clone(); geometry.applyMatrix4(matrix);
  const positions=geometry.getAttribute("position"), normals=geometry.getAttribute("normal");
  const output:number[]=[], outputNormals:number[]=[];
  for(let offset=0;offset<positions.count;offset+=3){
    let polygon=[0,1,2].map(index=>({p:new THREE.Vector3().fromBufferAttribute(positions,offset+index),n:new THREE.Vector3().fromBufferAttribute(normals,offset+index)}));
    for(const plane of planes){
      const next:typeof polygon=[];
      polygon.forEach((a,index)=>{const b=polygon[(index+1)%polygon.length], da=plane.distanceToPoint(a.p),db=plane.distanceToPoint(b.p);if(da>=0)next.push(a);if((da>=0)!==(db>=0)){const t=da/(da-db);next.push({p:a.p.clone().lerp(b.p,t),n:a.n.clone().lerp(b.n,t).normalize()});}});
      polygon=next;
    }
    for(let index=1;index<polygon.length-1;index++)for(const vertex of [polygon[0],polygon[index],polygon[index+1]]){output.push(...vertex.p.toArray());outputNormals.push(...vertex.n.toArray());}
  }
  geometry.dispose();
  return new THREE.BufferGeometry().setAttribute("position",new THREE.Float32BufferAttribute(output,3)).setAttribute("normal",new THREE.Float32BufferAttribute(outputNormals,3));
}
