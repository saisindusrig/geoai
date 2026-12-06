"use client";

import * as THREE from "three";

export type PbrTextureKind = "concrete" | "asphalt" | "steel" | "hardware" | "ground";

export type PbrTextureSet = {
  map: THREE.CanvasTexture;
  normalMap: THREE.CanvasTexture;
  roughnessMap: THREE.CanvasTexture;
};

const textureCache = new Map<PbrTextureKind, PbrTextureSet>();

function pseudoNoise(x: number, y: number, seed: number) {
  const n = Math.sin(x * 12.9898 + y * 78.233 + seed * 37.719) * 43758.5453;
  return n - Math.floor(n);
}

/** Seamless smooth value noise on a power-of-two periodic grid (for architectural limestone ground). */
function smoothPeriodicNoise(x: number, y: number, size: number, cells: number, seed: number) {
  const gx = (x / size) * cells;
  const gy = (y / size) * cells;
  const x0 = Math.floor(gx);
  const y0 = Math.floor(gy);
  const tx = gx - x0;
  const ty = gy - y0;
  const ux = tx * tx * (3 - 2 * tx);
  const uy = ty * ty * (3 - 2 * ty);

  const ix0 = x0 % cells;
  const ix1 = (x0 + 1) % cells;
  const iy0 = y0 % cells;
  const iy1 = (y0 + 1) % cells;

  const v00 = pseudoNoise(ix0, iy0, seed);
  const v10 = pseudoNoise(ix1, iy0, seed);
  const v01 = pseudoNoise(ix0, iy1, seed);
  const v11 = pseudoNoise(ix1, iy1, seed);

  const a = v00 + (v10 - v00) * ux;
  const b = v01 + (v11 - v01) * ux;
  return a + (b - a) * uy;
}

function buildNormalFromHeight(height: Float32Array, size: number, strength: number): THREE.CanvasTexture {
  const canvas = document.createElement("canvas");
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext("2d")!;
  const img = ctx.createImageData(size, size);

  const sample = (x: number, y: number) => height[((y + size) % size) * size + ((x + size) % size)];

  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const dx = (sample(x + 1, y) - sample(x - 1, y)) * strength;
      const dy = (sample(x, y + 1) - sample(x, y - 1)) * strength;
      const nx = -dx;
      const ny = -dy;
      const nz = 1;
      const len = Math.hypot(nx, ny, nz) || 1;
      const idx = (y * size + x) * 4;
      img.data[idx] = Math.round(((nx / len) * 0.5 + 0.5) * 255);
      img.data[idx + 1] = Math.round(((ny / len) * 0.5 + 0.5) * 255);
      img.data[idx + 2] = Math.round(((nz / len) * 0.5 + 0.5) * 255);
      img.data[idx + 3] = 255;
    }
  }
  ctx.putImageData(img, 0, 0);
  const tex = new THREE.CanvasTexture(canvas);
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.anisotropy = 8;
  return tex;
}

/** Procedural PBR texture set (albedo map, normalMap, roughnessMap), cached per material kind. */
export function getMaterialTextures(kind: PbrTextureKind): PbrTextureSet | null {
  if (typeof document === "undefined") return null;
  const existing = textureCache.get(kind);
  if (existing) return existing;

  const size = kind === "ground" ? 512 : kind === "concrete" ? 256 : 128;
  const colorCanvas = document.createElement("canvas");
  colorCanvas.width = size;
  colorCanvas.height = size;
  const cCtx = colorCanvas.getContext("2d");

  const roughCanvas = document.createElement("canvas");
  roughCanvas.width = size;
  roughCanvas.height = size;
  const rCtx = roughCanvas.getContext("2d");

  if (!cCtx || !rCtx) return null;

  const cImg = cCtx.createImageData(size, size);
  const rImg = rCtx.createImageData(size, size);
  const height = new Float32Array(size * size);

  for (let y = 0; y < size; y++) {
    const streak = (pseudoNoise(0, y, 7) - 0.5) * 0.18;
    for (let x = 0; x < size; x++) {
      const idx = (y * size + x) * 4;
      const fine = pseudoNoise(x, y, 1);
      const coarse = pseudoNoise(Math.floor(x / 6), Math.floor(y / 6), 3);
      const rainStreak = (pseudoNoise(Math.floor(x / 4), Math.floor(y / 32), 17) - 0.5) * 0.22;

      let h = 0.5;
      let r = 205;
      let g = 205;
      let b = 205;
      let rough = 225;

      if (kind === "ground") {
        // Bright cool architectural limestone / pale slate (#e6ecf2 to #f6f8fb — matches #FFFFFF UI)
        const macro = smoothPeriodicNoise(x, y, size, 8, 31);
        const mid = smoothPeriodicNoise(x, y, size, 32, 47);
        const grain = smoothPeriodicNoise(x, y, size, 128, 61);
        const strata = Math.sin((y / size) * Math.PI * 10 + macro * 2.2) * 0.5 + 0.5;

        h = 0.5 + (macro - 0.5) * 0.22 + (mid - 0.5) * 0.14 + (grain - 0.5) * 0.1 + (fine - 0.5) * 0.06;

        const base = Math.max(
          228,
          Math.min(250, Math.round(240 + (macro - 0.5) * 11 + (mid - 0.5) * 8 + (strata - 0.5) * 5 + (fine - 0.5) * 5))
        );
        r = Math.max(222, base - 4);
        g = base;
        b = Math.min(254, base + 5);
        rough = Math.max(224, Math.min(250, Math.round(240 - (mid - 0.5) * 12)));
      } else if (kind === "concrete") {
        const pit = fine > 0.955 ? -0.26 : fine < 0.03 ? -0.15 : 0;
        const seam = x % 64 === 0 || y % 64 === 0 ? -0.32 : 0;
        const dx = (x % 64) - 32;
        const dy = (y % 64) - 32;
        const dimple = dx * dx + dy * dy < 6 ? -0.26 : 0;
        h = 0.55 + (fine - 0.5) * 0.18 + (coarse - 0.5) * 0.15 + pit + seam + dimple;
        const lum = Math.max(115, Math.min(232, Math.round(202 + (h - 0.55) * 125 + rainStreak * 95)));
        r = g = b = lum;
        rough = Math.max(204, Math.min(252, Math.round(230 - (h - 0.55) * 40)));
      } else if (kind === "asphalt") {
        const speckle = fine > 0.91 ? 0.25 : fine < 0.14 ? -0.2 : 0;
        h = 0.5 + (fine - 0.5) * 0.3 + (coarse - 0.5) * 0.14 + speckle;
        const lum = Math.max(145, Math.min(236, Math.round(198 + (h - 0.5) * 115)));
        r = g = b = lum;
        rough = Math.max(205, Math.min(252, Math.round(236 - speckle * 30)));
      } else if (kind === "steel") {
        h = 0.5 + streak * 0.5 + (fine - 0.5) * 0.1;
        const lum = Math.max(188, Math.min(240, Math.round(220 + (h - 0.5) * 65)));
        r = g = b = lum;
        rough = Math.max(85, Math.min(138, Math.round(108 - streak * 40)));
      } else {
        h = 0.5 + streak * 0.55 + (fine - 0.5) * 0.08;
        const lum = Math.max(198, Math.min(244, Math.round(226 + (h - 0.5) * 55)));
        r = g = b = lum;
        rough = Math.max(68, Math.min(118, Math.round(88 - streak * 35)));
      }

      height[y * size + x] = h;

      cImg.data[idx] = r;
      cImg.data[idx + 1] = g;
      cImg.data[idx + 2] = b;
      cImg.data[idx + 3] = 255;

      rImg.data[idx] = rough;
      rImg.data[idx + 1] = rough;
      rImg.data[idx + 2] = rough;
      rImg.data[idx + 3] = 255;
    }
  }

  cCtx.putImageData(cImg, 0, 0);
  rCtx.putImageData(rImg, 0, 0);

  const map = new THREE.CanvasTexture(colorCanvas);
  map.wrapS = THREE.RepeatWrapping;
  map.wrapT = THREE.RepeatWrapping;
  map.repeat.set(
    kind === "ground" ? 8 : kind === "asphalt" ? 6 : 3,
    kind === "ground" ? 8 : kind === "asphalt" ? 2 : 3
  );
  map.anisotropy = 8;
  map.colorSpace = THREE.SRGBColorSpace;
  map.needsUpdate = true;

  const roughnessMap = new THREE.CanvasTexture(roughCanvas);
  roughnessMap.wrapS = THREE.RepeatWrapping;
  roughnessMap.wrapT = THREE.RepeatWrapping;
  roughnessMap.repeat.copy(map.repeat);
  roughnessMap.anisotropy = 8;
  roughnessMap.needsUpdate = true;

  const normalStrength =
    kind === "ground" ? 0.65 : kind === "concrete" || kind === "asphalt" ? 2.8 : 1.2;
  const normalMap = buildNormalFromHeight(height, size, normalStrength);
  normalMap.repeat.copy(map.repeat);
  normalMap.needsUpdate = true;

  const set = { map, normalMap, roughnessMap };
  textureCache.set(kind, set);
  return set;
}