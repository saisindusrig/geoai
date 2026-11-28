import { beforeEach, describe, expect, it, vi } from "vitest";
const apiMock = vi.hoisted(() => ({ get: vi.fn(), apiUrl: vi.fn() }));
vi.mock("@/lib/api", () => ({ api: { get: apiMock.get }, apiUrl: apiMock.apiUrl }));
beforeEach(() => { vi.resetModules(); vi.clearAllMocks(); });
function cesium() {
  return {
    IonImageryProvider: { fromAssetId: vi.fn() },
    UrlTemplateImageryProvider: vi.fn(function (this: Record<string, unknown>, opts: Record<string, unknown>) { Object.assign(this, { urlTemplate: true }, opts); }),
    TileMapServiceImageryProvider: { fromUrl: vi.fn().mockResolvedValue({ reference: true }) },
    buildModuleUrl: vi.fn((path: string) => `/cesium/${path}`),
  };
}
const sampleProviders = {
  satellite_config: { provider: "esri", max_zoom: 19, tile_size: 256, url_template: "https://server.arcgisonline.com/tile/{z}/{y}/{x}", attribution: "Esri" },
  terrain_config: { provider: "esri", max_zoom: 17, tile_size: 256, url_template: "https://server.arcgisonline.com/topo/{z}/{y}/{x}", attribution: "Esri" },
  mapbox_available: false,
  cesium_ion_available: false,
  google_3d_tiles_available: false,
};
describe("Cesium imagery", () => {
  it("falls back to tile-providers Esri imagery when Ion token is null", async () => {
    apiMock.get.mockResolvedValueOnce(sampleProviders);
    const C = cesium(); const { loadCesiumBasemapProvider } = await import("./map-imagery");
    const provider = await loadCesiumBasemapProvider(C, "satellite", null);
    expect(apiMock.get).toHaveBeenCalledWith("/api/geocode/tile-providers");
    expect(provider).toMatchObject({ urlTemplate: true, url: sampleProviders.satellite_config.url_template });
  });
  it("uses Ion when configured", async () => {
    const C = cesium(); C.IonImageryProvider.fromAssetId.mockResolvedValue({ ion: true });
    const { loadCesiumBasemapProvider } = await import("./map-imagery");
    expect(await loadCesiumBasemapProvider(C, "satellite", "configured")).toEqual({ ion: true });
    expect(C.TileMapServiceImageryProvider.fromUrl).not.toHaveBeenCalled();
  });
  it("falls back to bundled Cesium reference imagery if both Ion and tile-providers fail", async () => {
    apiMock.get.mockRejectedValueOnce(new Error("Network error"));
    const C = cesium(); C.IonImageryProvider.fromAssetId.mockRejectedValue(new Error("Unauthorized"));
    const { loadCesiumBasemapProvider } = await import("./map-imagery");
    expect(await loadCesiumBasemapProvider(C, "satellite", "expired")).toEqual({ reference: true });
  });
});
