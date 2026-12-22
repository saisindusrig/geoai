"use client";

import { useEffect, useRef } from "react";
import { useDeviceDarkMode } from "@/hooks/useDeviceDarkMode";
import type { GeoJSONGeometry } from "@/lib/types";

export interface PreviewComponent {
  kind: "box" | "extrusion" | "cylinder";
  size?: [number, number, number];
  footprint_xy?: [number, number][];
  height_m?: number;
  start?: [number, number, number];
  end?: [number, number, number];
  radius_m?: number;
  pos: [number, number, number];
  rot: [number, number, number];
  scale: [number, number, number];
  color: string;
  category?: string;
}

export interface ProjectPreviewGeometry {
  source: string;
  revision_id?: number;
  components: PreviewComponent[];
}

interface Vec3 {
  x: number;
  y: number;
  z: number;
}

interface ProjectedFace {
  pts: Array<[number, number]>;
  depth: number;
  fill: string;
  stroke: string;
  lineWidth: number;
}

const DEG2RAD = Math.PI / 180;

function rotateEulerXYZ(v: Vec3, rotDeg: [number, number, number]): Vec3 {
  const rx = (rotDeg[0] || 0) * DEG2RAD;
  const ry = (rotDeg[1] || 0) * DEG2RAD;
  const rz = (rotDeg[2] || 0) * DEG2RAD;

  let { x, y, z } = v;
  if (rx !== 0) {
    const cx = Math.cos(rx);
    const sx = Math.sin(rx);
    const ny = y * cx - z * sx;
    const nz = y * sx + z * cx;
    y = ny;
    z = nz;
  }
  if (ry !== 0) {
    const cy = Math.cos(ry);
    const sy = Math.sin(ry);
    const nx = x * cy + z * sy;
    const nz = -x * sy + z * cy;
    x = nx;
    z = nz;
  }
  if (rz !== 0) {
    const cz = Math.cos(rz);
    const sz = Math.sin(rz);
    const nx = x * cz - y * sz;
    const ny = x * sz + y * cz;
    x = nx;
    y = ny;
  }
  return { x, y, z };
}

/** Transform local component ENU vertex -> Three.js/display Y-up vertex (x, z, -y). */
function toDisplayPoint(
  local: Vec3,
  pos: [number, number, number],
  rotDeg: [number, number, number],
  scale: [number, number, number],
): Vec3 {
  const scaled = {
    x: local.x * (scale[0] ?? 1),
    y: local.y * (scale[1] ?? 1),
    z: local.z * (scale[2] ?? 1),
  };
  const r = rotateEulerXYZ(scaled, rotDeg);
  const enuX = r.x + (pos[0] ?? 0);
  const enuY = r.y + (pos[1] ?? 0);
  const enuZ = r.z + (pos[2] ?? 0);
  return { x: enuX, y: enuZ, z: -enuY };
}

function parseRgb(hex: string): [number, number, number] {
  const clean = hex.trim().replace(/^#/, "");
  if (/^[0-9a-f]{3}$/i.test(clean)) {
    return [
      parseInt(clean[0] + clean[0], 16),
      parseInt(clean[1] + clean[1], 16),
      parseInt(clean[2] + clean[2], 16),
    ];
  }
  if (/^[0-9a-f]{6}$/i.test(clean)) {
    return [
      parseInt(clean.slice(0, 2), 16),
      parseInt(clean.slice(2, 4), 16),
      parseInt(clean.slice(4, 6), 16),
    ];
  }
  return [148, 163, 184];
}

function shadeHex(hex: string, factor: number, darkMode: boolean): string {
  const [r0, g0, b0] = parseRgb(hex);
  const lift = darkMode ? 12 : 0;
  const r = Math.max(0, Math.min(255, Math.round(r0 * factor + lift)));
  const g = Math.max(0, Math.min(255, Math.round(g0 * factor + lift)));
  const b = Math.max(0, Math.min(255, Math.round(b0 * factor + lift)));
  return `rgb(${r}, ${g}, ${b})`;
}

function cross(a: Vec3, b: Vec3): Vec3 {
  return {
    x: a.y * b.z - a.z * b.y,
    y: a.z * b.x - a.x * b.z,
    z: a.x * b.y - a.y * b.x,
  };
}

function normalize(v: Vec3): Vec3 {
  const len = Math.hypot(v.x, v.y, v.z) || 1;
  return { x: v.x / len, y: v.y / len, z: v.z / len };
}

function extractRings(geom: GeoJSONGeometry | null | undefined): Array<Array<[number, number]>> {
  if (!geom) return [];
  if (geom.type === "Polygon" && Array.isArray(geom.coordinates)) {
    const outer = geom.coordinates[0];
    return Array.isArray(outer) && outer.length >= 2 ? [outer as Array<[number, number]>] : [];
  }
  if (geom.type === "LineString" && Array.isArray(geom.coordinates) && geom.coordinates.length >= 2) {
    return [geom.coordinates as Array<[number, number]>];
  }
  return [];
}

function drawDraftingGrid(
  ctx: CanvasRenderingContext2D,
  w: number,
  h: number,
  darkMode: boolean,
) {
  ctx.fillStyle = darkMode ? "#18191C" : "#F1F5F9";
  ctx.fillRect(0, 0, w, h);

  const step = 22;
  ctx.strokeStyle = darkMode ? "rgba(184, 192, 204, 0.08)" : "rgba(15, 23, 42, 0.06)";
  ctx.lineWidth = 1;
  ctx.beginPath();
  for (let x = (w % step) * 0.5; x < w; x += step) {
    ctx.moveTo(x, 0);
    ctx.lineTo(x, h);
  }
  for (let y = (h % step) * 0.5; y < h; y += step) {
    ctx.moveTo(0, y);
    ctx.lineTo(w, y);
  }
  ctx.stroke();
}

function drawGeoJsonFootprint(
  ctx: CanvasRenderingContext2D,
  w: number,
  h: number,
  boundary: GeoJSONGeometry | null | undefined,
  alignment: GeoJSONGeometry | null | undefined,
  darkMode: boolean,
): boolean {
  const bRings = extractRings(boundary);
  const aRings = extractRings(alignment);
  const all = [...bRings, ...aRings];
  if (all.length === 0) return false;

  let minX = Infinity;
  let maxX = -Infinity;
  let minY = Infinity;
  let maxY = -Infinity;
  for (const ring of all) {
    for (const [lng, lat] of ring) {
      if (!Number.isFinite(lng) || !Number.isFinite(lat)) continue;
      if (lng < minX) minX = lng;
      if (lng > maxX) maxX = lng;
      if (lat < minY) minY = lat;
      if (lat > maxY) maxY = lat;
    }
  }
  if (!Number.isFinite(minX)) return false;

  const spanX = Math.max(1e-6, maxX - minX);
  const spanY = Math.max(1e-6, maxY - minY);
  const pad = 28;
  const scale = Math.min((w - pad * 2) / spanX, (h - pad * 2) / spanY);
  const cx = (minX + maxX) * 0.5;
  const cy = (minY + maxY) * 0.5;
  const toPt = (lng: number, lat: number): [number, number] => [
    w * 0.5 + (lng - cx) * scale,
    h * 0.5 - (lat - cy) * scale,
  ];

  for (const ring of bRings) {
    ctx.beginPath();
    ring.forEach(([lng, lat], i) => {
      const [px, py] = toPt(lng, lat);
      if (i === 0) ctx.moveTo(px, py);
      else ctx.lineTo(px, py);
    });
    ctx.closePath();
    ctx.fillStyle = darkMode ? "rgba(255, 255, 255, 0.12)" : "rgba(15, 118, 110, 0.12)";
    ctx.fill();
    ctx.strokeStyle = darkMode ? "rgba(255, 255, 255, 0.72)" : "rgba(15, 118, 110, 0.75)";
    ctx.lineWidth = 1.6;
    ctx.stroke();
  }

  for (const line of aRings) {
    ctx.beginPath();
    line.forEach(([lng, lat], i) => {
      const [px, py] = toPt(lng, lat);
      if (i === 0) ctx.moveTo(px, py);
      else ctx.lineTo(px, py);
    });
    ctx.strokeStyle = darkMode ? "rgba(245, 185, 74, 0.8)" : "rgba(180, 83, 9, 0.75)";
    ctx.lineWidth = 2;
    ctx.stroke();
  }
  return true;
}

const BOX_FACES: Array<[number, number, number, number]> = [
  [0, 1, 2, 3], // bottom
  [4, 7, 6, 5], // top
  [0, 4, 5, 1], // front
  [2, 6, 7, 3], // back
  [1, 5, 6, 2], // right
  [3, 7, 4, 0], // left
];

function draw3DPreview(
  ctx: CanvasRenderingContext2D,
  w: number,
  h: number,
  components: PreviewComponent[],
  darkMode: boolean,
): boolean {
  if (!components.length) return false;

  // Build world-space face list in Y-up display frame
  const worldFaces: Array<{ verts: Vec3[]; color: string }> = [];
  let minX = Infinity;
  let maxX = -Infinity;
  let minY = Infinity;
  let maxY = -Infinity;
  let minZ = Infinity;
  let maxZ = -Infinity;

  const track = (v: Vec3) => {
    if (v.x < minX) minX = v.x;
    if (v.x > maxX) maxX = v.x;
    if (v.y < minY) minY = v.y;
    if (v.y > maxY) maxY = v.y;
    if (v.z < minZ) minZ = v.z;
    if (v.z > maxZ) maxZ = v.z;
  };

  for (const c of components) {
    const color = c.color || "#94a3b8";
    if (c.kind === "box" && c.size) {
      const hx = c.size[0] * 0.5;
      const hy = c.size[1] * 0.5;
      const hz = c.size[2] * 0.5;
      const raw: Vec3[] = [
        { x: -hx, y: -hy, z: -hz },
        { x: hx, y: -hy, z: -hz },
        { x: hx, y: hy, z: -hz },
        { x: -hx, y: hy, z: -hz },
        { x: -hx, y: -hy, z: hz },
        { x: hx, y: -hy, z: hz },
        { x: hx, y: hy, z: hz },
        { x: -hx, y: hy, z: hz },
      ];
      const world = raw.map((p) => {
        const dp = toDisplayPoint(p, c.pos, c.rot, c.scale);
        track(dp);
        return dp;
      });
      for (const fi of BOX_FACES) {
        worldFaces.push({
          verts: [world[fi[0]], world[fi[1]], world[fi[2]], world[fi[3]]],
          color,
        });
      }
    } else if (c.kind === "extrusion" && c.footprint_xy && c.footprint_xy.length >= 3) {
      const hd = (c.height_m ?? 1) * 0.5;
      const bot = c.footprint_xy.map(([px, py]) => {
        const dp = toDisplayPoint({ x: px, y: py, z: -hd }, c.pos, c.rot, c.scale);
        track(dp);
        return dp;
      });
      const top = c.footprint_xy.map(([px, py]) => {
        const dp = toDisplayPoint({ x: px, y: py, z: hd }, c.pos, c.rot, c.scale);
        track(dp);
        return dp;
      });
      worldFaces.push({ verts: top, color });
      worldFaces.push({ verts: [...bot].reverse(), color });
      for (let i = 0; i < bot.length; i++) {
        const j = (i + 1) % bot.length;
        worldFaces.push({ verts: [bot[i], bot[j], top[j], top[i]], color });
      }
    } else if (c.kind === "cylinder" && c.start && c.end) {
      const a = toDisplayPoint({ x: c.start[0], y: c.start[1], z: c.start[2] }, c.pos, c.rot, c.scale);
      const b = toDisplayPoint({ x: c.end[0], y: c.end[1], z: c.end[2] }, c.pos, c.rot, c.scale);
      track(a);
      track(b);
      const r = Math.max(0.08, c.radius_m ?? 0.2);
      const dir = normalize({ x: b.x - a.x, y: b.y - a.y, z: b.z - a.z });
      const ref = Math.abs(dir.y) > 0.9 ? { x: 1, y: 0, z: 0 } : { x: 0, y: 1, z: 0 };
      const u = normalize(cross(dir, ref));
      const v = normalize(cross(dir, u));
      const sides = 6;
      const ringA: Vec3[] = [];
      const ringB: Vec3[] = [];
      for (let s = 0; s < sides; s++) {
        const ang = (s / sides) * Math.PI * 2;
        const ox = (u.x * Math.cos(ang) + v.x * Math.sin(ang)) * r;
        const oy = (u.y * Math.cos(ang) + v.y * Math.sin(ang)) * r;
        const oz = (u.z * Math.cos(ang) + v.z * Math.sin(ang)) * r;
        ringA.push({ x: a.x + ox, y: a.y + oy, z: a.z + oz });
        ringB.push({ x: b.x + ox, y: b.y + oy, z: b.z + oz });
      }
      for (let s = 0; s < sides; s++) {
        const t = (s + 1) % sides;
        worldFaces.push({ verts: [ringA[s], ringA[t], ringB[t], ringB[s]], color });
      }
      worldFaces.push({ verts: ringB, color });
    }
  }

  if (!worldFaces.length || !Number.isFinite(minX)) return false;

  const cx = (minX + maxX) * 0.5;
  const cy = (minY + maxY) * 0.5;
  const cz = (minZ + maxZ) * 0.5;

  // Isometric hero camera angle matching PrecisionCadViewport feel
  const yaw = -36 * DEG2RAD;
  const pitch = 24 * DEG2RAD;
  const cyaw = Math.cos(yaw);
  const syaw = Math.sin(yaw);
  const cpitch = Math.cos(pitch);
  const spitch = Math.sin(pitch);

  const projectRaw = (v: Vec3): { sx: number; sy: number; depth: number } => {
    const dx = v.x - cx;
    const dy = v.y - cy;
    const dz = v.z - cz;
    const rx = dx * cyaw + dz * syaw;
    const rz = -dx * syaw + dz * cyaw;
    const ry = dy * cpitch - rz * spitch;
    const depth = dy * spitch + rz * cpitch;
    return { sx: rx, sy: -ry, depth };
  };

  // Compute screen-space bounds to fit cleanly inside card with breathing room on the right
  let pMinX = Infinity;
  let pMaxX = -Infinity;
  let pMinY = Infinity;
  let pMaxY = -Infinity;
  for (const f of worldFaces) {
    for (const v of f.verts) {
      const p = projectRaw(v);
      if (p.sx < pMinX) pMinX = p.sx;
      if (p.sx > pMaxX) pMaxX = p.sx;
      if (p.sy < pMinY) pMinY = p.sy;
      if (p.sy > pMaxY) pMaxY = p.sy;
    }
  }

  const spanW = Math.max(0.5, pMaxX - pMinX);
  const spanH = Math.max(0.5, pMaxY - pMinY);
  // Frame the real 3D model cleanly in the right-upper showcase area so left-aligned titles and bottom pills stay uncluttered.
  const scale = Math.min((w * 0.56) / spanW, (h * 0.72) / spanH);
  const pMidX = (pMinX + pMaxX) * 0.5;
  const pMidY = (pMinY + pMaxY) * 0.5;
  const offsetX = w * 0.7;
  const offsetY = h * 0.45;

  // Draw a subtle ground grid under the model at y = minY
  const groundSpan = Math.max(maxX - minX, maxZ - minZ, 8) * 1.15;
  const gridSteps = 6;
  const step = groundSpan / gridSteps;
  const gx0 = cx - groundSpan * 0.5;
  const gz0 = cz - groundSpan * 0.5;
  ctx.strokeStyle = darkMode ? "rgba(184, 192, 204, 0.14)" : "rgba(15, 23, 42, 0.10)";
  ctx.lineWidth = 0.8;
  ctx.beginPath();
  for (let i = 0; i <= gridSteps; i++) {
    const p1 = projectRaw({ x: gx0 + i * step, y: minY, z: gz0 });
    const p2 = projectRaw({ x: gx0 + i * step, y: minY, z: gz0 + groundSpan });
    ctx.moveTo(offsetX + (p1.sx - pMidX) * scale, offsetY + (p1.sy - pMidY) * scale);
    ctx.lineTo(offsetX + (p2.sx - pMidX) * scale, offsetY + (p2.sy - pMidY) * scale);

    const q1 = projectRaw({ x: gx0, y: minY, z: gz0 + i * step });
    const q2 = projectRaw({ x: gx0 + groundSpan, y: minY, z: gz0 + i * step });
    ctx.moveTo(offsetX + (q1.sx - pMidX) * scale, offsetY + (q1.sy - pMidY) * scale);
    ctx.lineTo(offsetX + (q2.sx - pMidX) * scale, offsetY + (q2.sy - pMidY) * scale);
  }
  ctx.stroke();

  const lightDir = normalize({ x: 0.45, y: 0.82, z: 0.36 });
  const projected: ProjectedFace[] = [];
  const edgeStroke = darkMode ? "rgba(15, 23, 42, 0.48)" : "rgba(15, 23, 42, 0.28)";

  for (const f of worldFaces) {
    if (f.verts.length < 3) continue;
    const e1 = {
      x: f.verts[1].x - f.verts[0].x,
      y: f.verts[1].y - f.verts[0].y,
      z: f.verts[1].z - f.verts[0].z,
    };
    const e2 = {
      x: f.verts[2].x - f.verts[0].x,
      y: f.verts[2].y - f.verts[0].y,
      z: f.verts[2].z - f.verts[0].z,
    };
    const n = normalize(cross(e1, e2));
    // Two-sided Lambert shading so roof panels and thin walls always read clearly
    const dot = Math.abs(n.x * lightDir.x + n.y * lightDir.y + n.z * lightDir.z);
    const shade = 0.56 + 0.48 * dot;

    let depthSum = 0;
    const pts: Array<[number, number]> = [];
    for (const v of f.verts) {
      const p = projectRaw(v);
      depthSum += p.depth;
      pts.push([offsetX + (p.sx - pMidX) * scale, offsetY + (p.sy - pMidY) * scale]);
    }
    projected.push({
      pts,
      depth: depthSum / f.verts.length,
      fill: shadeHex(f.color, shade, darkMode),
      stroke: edgeStroke,
      lineWidth: 0.6,
    });
  }

  projected.sort((a, b) => a.depth - b.depth);
  ctx.lineJoin = "round";
  for (const pf of projected) {
    ctx.beginPath();
    pf.pts.forEach(([x, y], i) => {
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.closePath();
    ctx.fillStyle = pf.fill;
    ctx.fill();
    ctx.strokeStyle = pf.stroke;
    ctx.lineWidth = pf.lineWidth;
    ctx.stroke();
  }
  return true;
}

export default function ProjectCardPreview({
  geometry,
  boundary,
  alignment,
}: {
  geometry?: ProjectPreviewGeometry | null;
  boundary?: GeoJSONGeometry | null;
  alignment?: GeoJSONGeometry | null;
}) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const darkMode = useDeviceDarkMode();

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;

    const render = () => {
      const rect = canvas.getBoundingClientRect();
      const w = Math.max(180, Math.round(rect.width || 360));
      const h = Math.max(120, Math.round(rect.height || 180));
      const dpr = Math.min(2, typeof window !== "undefined" ? window.devicePixelRatio || 1 : 1);
      if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
        canvas.width = Math.round(w * dpr);
        canvas.height = Math.round(h * dpr);
      }
      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

      drawDraftingGrid(ctx, w, h, darkMode);
      const drew3d = geometry?.components?.length
        ? draw3DPreview(ctx, w, h, geometry.components, darkMode)
        : false;
      if (!drew3d) {
        drawGeoJsonFootprint(ctx, w, h, boundary, alignment, darkMode);
      }
    };

    render();
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(render);
    ro.observe(canvas);
    return () => ro.disconnect();
  }, [geometry, boundary, alignment, darkMode]);

  return (
    <canvas
      ref={canvasRef}
      aria-hidden="true"
      className="hub-card-bg-img block h-full w-full"
    />
  );
}
