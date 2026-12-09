import type * as CesiumTypes from "cesium";

export interface SunVectorEnu {
  /** Azimuth in degrees clockwise from North (0 = N, 90 = E, 180 = S, 270 = W). */
  azimuthDeg: number;
  /** Solar elevation angle in degrees above horizon (0..90). */
  elevationDeg: number;
}

const DEFAULT_SUN: SunVectorEnu = { azimuthDeg: 315, elevationDeg: 38 };

function sunVectorFromAngles(sun: SunVectorEnu): [number, number, number] {
  const azRad = (sun.azimuthDeg * Math.PI) / 180;
  const elRad = (Math.max(8, Math.min(82, sun.elevationDeg)) * Math.PI) / 180;
  const cosEl = Math.cos(elRad);
  // AWS Terrain Normals: +X = East, +Y = North (or -Y depending on Y orientation; screen Y down -> North is +Y in normal vector)
  const lx = Math.sin(azRad) * cosEl;
  const ly = Math.cos(azRad) * cosEl;
  const lz = Math.sin(elRad);
  return [lx, ly, lz];
}

/**
 * Converts a 256x256 AWS Terrain Normals tile (RGB = surface normal vector)
 * into a transparent directional hillshade canvas so flat ground has zero tint
 * while ridges, slopes, valleys, and riverbanks show crisp sunlit relief.
 */
function shadeNormalTileToCanvas(
  img: HTMLImageElement,
  sun: SunVectorEnu,
): HTMLCanvasElement {
  const size = 256;
  const canvas = document.createElement("canvas");
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  if (!ctx) return canvas;

  ctx.drawImage(img, 0, 0, size, size);
  let imageData: ImageData;
  try {
    imageData = ctx.getImageData(0, 0, size, size);
  } catch {
    // Tainted canvas fallback if CORS headers are absent
    return canvas;
  }

  const data = imageData.data;
  const [lx, ly, lz] = sunVectorFromAngles(sun);
  const flatDot = lz; // dot((0, 0, 1), sun) = lz

  for (let i = 0; i < data.length; i += 4) {
    const nx = data[i] / 127.5 - 1.0;
    const ny = data[i + 1] / 127.5 - 1.0;
    const nz = Math.max(0.0, data[i + 2] / 127.5 - 1.0);
    const invLen = 1.0 / (Math.hypot(nx, ny, nz) || 1.0);

    const nX = nx * invLen;
    const nY = ny * invLen;
    const nZ = nz * invLen;

    const slopeMag = Math.hypot(nX, nY);
    if (slopeMag < 0.035) {
      // Keep flat ground 100% transparent so base imagery stays clean
      data[i + 3] = 0;
      continue;
    }

    const dot = Math.max(0, nX * lx + nY * ly + nZ * lz);
    const delta = dot - flatDot;
    const reliefStrength = Math.min(1.0, slopeMag * 2.1);

    if (delta >= 0) {
      // Sun-facing slope: full-strength sunlit highlight (no fade)
      const intensity = Math.min(1.0, delta * 3.0) * reliefStrength;
      data[i] = 255;
      data[i + 1] = 250;
      data[i + 2] = 235;
      data[i + 3] = Math.round(intensity * 210);
    } else {
      // Shadow-facing slope: full-strength deep slate shadow (no fade)
      const intensity = Math.min(1.0, -delta * 3.2) * reliefStrength;
      data[i] = 12;
      data[i + 1] = 20;
      data[i + 2] = 36;
      data[i + 3] = Math.round(intensity * 255);
    }
  }

  ctx.putImageData(imageData, 0, 0);
  return canvas;
}

/**
 * Creates a Cesium ImageryProvider that turns AWS Terrain Normals
 * (`https://s3.amazonaws.com/elevation-tiles-prod/normal/{z}/{x}/{y}.png`)
 * into transparent, sun-synced directional hillshade tiles.
 */
export function createTerrainReliefImageryProvider(
  Cesium: typeof CesiumTypes,
  options?: {
    getSunAngles?: () => SunVectorEnu;
    onTileError?: () => void;
  },
) {
  const tilingScheme = new Cesium.WebMercatorTilingScheme();
  const errorEvent = new Cesium.Event();
  const getSunAngles = options?.getSunAngles ?? (() => DEFAULT_SUN);
  let errorSignaled = false;

  const provider = {
    url: "https://s3.amazonaws.com/elevation-tiles-prod/normal/{z}/{x}/{y}.png",
    tileWidth: 256,
    tileHeight: 256,
    maximumLevel: 15,
    minimumLevel: 0,
    tilingScheme,
    rectangle: tilingScheme.rectangle,
    hasAlphaChannel: true,
    ready: true,
    readyPromise: Promise.resolve(true),
    errorEvent,
    credit: new Cesium.Credit("Mapzen / AWS Terrain Normals"),
    requestImage(x: number, y: number, level: number) {
      if (level > 15) return undefined;
      const url = `https://s3.amazonaws.com/elevation-tiles-prod/normal/${level}/${x}/${y}.png`;
      return new Promise<HTMLCanvasElement | undefined>((resolve) => {
        const img = new Image();
        img.crossOrigin = "anonymous";
        img.onload = () => {
          resolve(shadeNormalTileToCanvas(img, getSunAngles()));
        };
        img.onerror = () => {
          if (!errorSignaled) {
            errorSignaled = true;
            options?.onTileError?.();
            errorEvent.raiseEvent(new Error(`Terrain normal tile failed: ${url}`));
          }
          resolve(undefined);
        };
        img.src = url;
      });
    },
    pickFeatures() {
      return undefined;
    },
  };

  return provider;
}
