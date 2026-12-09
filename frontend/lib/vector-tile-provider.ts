import type * as CesiumTypes from "cesium";
import maplibregl from "maplibre-gl";
import { Protocol } from "pmtiles";

export interface VectorLayerVisibility {
  roads: boolean;
  railways: boolean;
  buildings: boolean;
  boundaries: boolean;
}

export const DEFAULT_VECTOR_STYLE_URL = "https://tiles.openfreemap.org/styles/liberty";

let pmtilesProtocolRegistered = false;

function ensurePmtilesProtocol() {
  if (pmtilesProtocolRegistered || typeof window === "undefined") return;
  try {
    const protocol = new Protocol();
    maplibregl.addProtocol("pmtiles", protocol.tile);
    pmtilesProtocolRegistered = true;
  } catch {
    // Protocol may already be registered
  }
}

function buildPmtilesStyle(pmtilesUrl: string): maplibregl.StyleSpecification {
  return {
    version: 8,
    sources: {
      protomaps: {
        type: "vector",
        url: `pmtiles://${pmtilesUrl}`,
      },
    },
    layers: [
      {
        id: "boundaries-admin",
        type: "line",
        source: "protomaps",
        "source-layer": "boundaries",
        paint: { "line-color": "#7c3aed", "line-width": 1.5, "line-dasharray": [3, 2] },
      },
      {
        id: "buildings-footprint",
        type: "fill",
        source: "protomaps",
        "source-layer": "buildings",
        paint: { "fill-color": "#cbd5e1", "fill-opacity": 0.45, "fill-outline-color": "#64748b" },
      },
      {
        id: "roads-network",
        type: "line",
        source: "protomaps",
        "source-layer": "roads",
        paint: { "line-color": "#f59e0b", "line-width": 2 },
      },
      {
        id: "railways-corridor",
        type: "line",
        source: "protomaps",
        "source-layer": "roads",
        filter: ["==", ["get", "kind"], "rail"],
        paint: { "line-color": "#e11d48", "line-width": 2.2, "line-dasharray": [4, 2] },
      },
    ],
  };
}

function classifyVectorLayer(layerId: string): keyof VectorLayerVisibility | null {
  const id = layerId.toLowerCase();
  if (/rail|transit|tram|subway/.test(id)) return "railways";
  if (/road|highway|street|motorway|trunk|primary|secondary|bridge|tunnel|path/.test(id)) return "roads";
  if (/building/.test(id)) return "buildings";
  if (/boundary|admin|parcel|border|country|state/.test(id)) return "boundaries";
  return null;
}

/**
 * High-DPI (2x, 512px) MapLibre / Protomaps vector tile renderer for Cesium ImageryLayer.
 */
export function createVectorTileImageryProvider(
  Cesium: typeof CesiumTypes,
  options: {
    visibility: VectorLayerVisibility;
    onError?: (message: string) => void;
  },
) {
  ensurePmtilesProtocol();

  const tileSize = 512;
  const tilingScheme = new Cesium.WebMercatorTilingScheme();
  const errorEvent = new Cesium.Event();
  let visibility = { ...options.visibility };
  let destroyed = false;
  let failed = false;

  const container = document.createElement("div");
  container.style.position = "fixed";
  container.style.left = "-9999px";
  container.style.top = "-9999px";
  container.style.width = `${tileSize / 2}px`;
  container.style.height = `${tileSize / 2}px`;
  container.style.pointerEvents = "none";
  document.body.appendChild(container);

  const pmtilesUrl = process.env.NEXT_PUBLIC_PROTOMAPS_PMTILES_URL?.trim();
  const style: string | maplibregl.StyleSpecification = pmtilesUrl
    ? buildPmtilesStyle(pmtilesUrl)
    : DEFAULT_VECTOR_STYLE_URL;

  let map: maplibregl.Map | null = null;
  let mapReady = false;
  let renderChain: Promise<void> = Promise.resolve();

  const applyVisibility = () => {
    if (!map || !mapReady) return;
    const layers = map.getStyle()?.layers ?? [];
    for (const layer of layers) {
      const cat = classifyVectorLayer(layer.id);
      if (cat) {
        map.setLayoutProperty(layer.id, "visibility", visibility[cat] ? "visible" : "none");
      } else {
        // Hide opaque base fills so vector lines/footprints overlay cleanly on Cesium imagery
        if (layer.type === "background") {
          map.setLayoutProperty(layer.id, "visibility", "none");
        }
      }
    }
  };

  try {
    map = new maplibregl.Map({
      container,
      style,
      center: [77.5946, 12.9716],
      zoom: 12,
      interactive: false,
      attributionControl: false,
      fadeDuration: 0,
      pixelRatio: 2,
      canvasContextAttributes: { preserveDrawingBuffer: true, alpha: true },
    });
    map.on("style.load", () => {
      mapReady = true;
      applyVisibility();
    });
    map.on("error", () => {
      if (!failed) {
        failed = true;
        options.onError?.("Vector tile style unreachable (offline or blocked); using base imagery.");
        errorEvent.raiseEvent(new Error("Vector tile style error"));
      }
    });
  } catch {
    failed = true;
    options.onError?.("MapLibre WebGL context unavailable; crisp vector tiles disabled.");
  }

  const blankCanvas = () => {
    const c = document.createElement("canvas");
    c.width = 1;
    c.height = 1;
    return c;
  };

  const renderTile = (x: number, y: number, level: number): Promise<HTMLCanvasElement> => {
    if (destroyed || failed || !map) return Promise.resolve(blankCanvas());

    const rect = tilingScheme.tileXYToRectangle(x, y, level);
    const centerLng = Cesium.Math.toDegrees((rect.west + rect.east) * 0.5);
    const centerLat = Cesium.Math.toDegrees((rect.south + rect.north) * 0.5);

    const job = renderChain.then(
      () =>
        new Promise<HTMLCanvasElement>((resolve) => {
          if (destroyed || failed || !map || !mapReady) {
            resolve(blankCanvas());
            return;
          }
          let done = false;
          const finish = () => {
            if (done) return;
            done = true;
            try {
              const src = map!.getCanvas();
              const out = document.createElement("canvas");
              out.width = tileSize;
              out.height = tileSize;
              const ctx = out.getContext("2d");
              if (ctx && src.width > 0 && src.height > 0) {
                ctx.drawImage(src, 0, 0, tileSize, tileSize);
              }
              resolve(out);
            } catch {
              resolve(blankCanvas());
            }
          };
          const timer = window.setTimeout(finish, 1800);
          map.once("idle", () => {
            window.clearTimeout(timer);
            finish();
          });
          map.jumpTo({ center: [centerLng, centerLat], zoom: Math.max(0, level) });
        }),
    );

    renderChain = job.then(
      () => undefined,
      () => undefined,
    );
    return job;
  };

  const provider = {
    url: pmtilesUrl || DEFAULT_VECTOR_STYLE_URL,
    tileWidth: tileSize,
    tileHeight: tileSize,
    maximumLevel: 19,
    minimumLevel: 2,
    tilingScheme,
    rectangle: tilingScheme.rectangle,
    tileDiscardPolicy: undefined,
    errorEvent,
    credit: new Cesium.Credit("OpenFreeMap / Protomaps Vector"),
    hasAlphaChannel: true,
    ready: true,
    readyPromise: Promise.resolve(true),
    requestImage(x: number, y: number, level: number) {
      return renderTile(x, y, level);
    },
    setLayerVisibility(next: VectorLayerVisibility) {
      visibility = { ...next };
      applyVisibility();
    },
    destroy() {
      destroyed = true;
      try {
        map?.remove();
      } catch {
        // ignore cleanup error
      }
      map = null;
      container.remove();
    },
  };

  return provider;
}
