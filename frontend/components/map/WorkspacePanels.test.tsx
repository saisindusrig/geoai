import React from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import EngineeringEvidencePanel from "./EngineeringEvidencePanel";
import SunStudyControls from "./SunStudyControls";
import { api } from "@/lib/api";
import { useProjectStore } from "@/stores/projectStore";

vi.mock("@/lib/api", () => ({ api: { get: vi.fn(), post: vi.fn(), put: vi.fn() }, formatApiErrorMessage: (error: Error) => error.message }));
vi.mock("@/components/layout/WorkspaceMapControl", () => ({ default: ({ children }: { children: React.ReactNode }) => <div>{children}</div> }));
vi.mock("@/components/map/CameraViewControls", () => ({ default: () => <div>Camera controls</div> }));
const keys = ["horizontal_crs", "vertical_reference", "units", "terrain", "coverage", "spatial_backend", "authoritative_raster"];
const evidence = (status: string) => ({ readiness: "VISUAL_REFERENCE", measurement_class: "VISUAL", evidence: Object.fromEntries(keys.map((key) => [key, { status }])) });
const origin = { lng: 77, lat: 12, elevation_m: 0, heading_deg: 20 };
beforeEach(() => { vi.clearAllMocks(); });
afterEach(cleanup);

describe("site data panel", () => {
  it("explains missing evidence and prevents unsupported placement requests", async () => {
    vi.mocked(api.get).mockImplementation(async (path) => path.endsWith("/evidence") ? evidence("MISSING") : { placement: null });
    render(<EngineeringEvidencePanel projectId={5} revisionId={2} origin={origin} onPlacement={vi.fn()} />);
    fireEvent(window, new Event("geoai:open-site-data"));
    await waitFor(() => expect(screen.queryByText("Checking project evidence…")).not.toBeInTheDocument());
    fireEvent.click(screen.getByRole("tab", { name: "Placement" }));
    expect(screen.getByRole("button", { name: "Place model on ground" })).toBeDisabled();
    expect(screen.getByText(/Ground placement needs/)).toBeInTheDocument();
    expect(api.post).not.toHaveBeenCalled();
  });

  it("resamples the accepted anchor, preserves its offset and uses the saved elevation", async () => {
    const saved = { longitude: 78, latitude: 13, elevation: 500, heading: 45, offset: 2, status: "VALID" };
    vi.mocked(api.get).mockImplementation(async (path) => path.endsWith("/evidence") ? evidence("VALID") : { placement: saved });
    vi.mocked(api.post).mockResolvedValue({ id: 10, status: "VALID", elevation: 510, vertical_reference: { type: "ELLIPSOIDAL" }, terrain_version_id: 4 });
    vi.mocked(api.put).mockResolvedValue({ status: "VALID", anchor_elevation: 511 });
    const onPlacement = vi.fn();
    render(<EngineeringEvidencePanel projectId={5} revisionId={2} origin={origin} onPlacement={onPlacement} />);
    fireEvent(window, new Event("geoai:open-site-data"));
    fireEvent.click(screen.getByRole("tab", { name: "Placement" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Resample ground & update" })).toBeEnabled());
    fireEvent.click(screen.getByRole("button", { name: "Resample ground & update" }));
    await waitFor(() => expect(onPlacement).toHaveBeenCalledWith({ ...saved, elevation: 511,vertical_reference:{type:"ELLIPSOIDAL"},terrain_version_id:4 }));
    expect(api.post).toHaveBeenCalledWith(expect.stringContaining("ground-samples"), { longitude: 78, latitude: 13 });
    expect(api.put).toHaveBeenCalledWith(expect.stringContaining("placements/2"), expect.objectContaining({ elevation_offset: 2, heading_deg: 45 }));
  });

  it("shows failed sampling without moving the model", async () => {
    vi.mocked(api.get).mockImplementation(async (path) => path.endsWith("/evidence") ? evidence("VALID") : { placement: null });
    vi.mocked(api.post).mockResolvedValue({ id: 11, status: "OUTSIDE_COVERAGE", elevation: null, failure_reason: "Outside accepted survey coverage" });
    const onPlacement = vi.fn();
    render(<EngineeringEvidencePanel projectId={5} revisionId={2} origin={origin} onPlacement={onPlacement} />);
    fireEvent(window, new Event("geoai:open-site-data"));
    fireEvent.click(screen.getByRole("tab", { name: "Placement" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Place model on ground" })).toBeEnabled());
    fireEvent.click(screen.getByRole("button", { name: "Place model on ground" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Outside accepted survey coverage");
    expect(onPlacement).not.toHaveBeenCalled();
    expect(api.put).not.toHaveBeenCalled();
  });
});

function scene() {
  const imagery = { saturation: 1, brightness: 1 };
  const viewer = { imageryLayers: { length: 1, get: () => imagery, layerAdded: { addEventListener: vi.fn(() => vi.fn()) } }, isDestroyed: () => false, clock: { currentTime: "", shouldAnimate: false, multiplier: 1 }, scene: { globe: {}, sun: { show: true }, moon: { show: true }, screenSpaceCameraController: {}, postUpdate: { addEventListener: vi.fn(() => vi.fn()) }, verticalExaggeration: 2, requestRender: vi.fn() }, shadowMap: {} };
  class Cartesian3 {
    static fromDegrees() { return new Cartesian3(); }
    static negate() { return new Cartesian3(); }
    static normalize(value: Cartesian3) { return value; }
  }
  const Cesium = { JulianDate: { fromIso8601: (value: string) => value }, ShadowMode: { DISABLED: 0, ENABLED: 1 }, Cartesian3, Color: { WHITE: {} }, SunLight: class {}, DirectionalLight: class {} };
  return { viewer, Cesium };
}
describe("scene and sunlight panel", () => {
  it("disables the sun, solar relief and time slider together", () => {
    const { viewer, Cesium } = scene();
    render(<SunStudyControls viewer={viewer as unknown as import("cesium").Viewer} Cesium={Cesium as unknown as typeof import("cesium")} longitude={77} latitude={12} buildingsAvailable terrainAvailable />);
    fireEvent.click(screen.getByRole("button", { name: "Map environment" }));
    expect(screen.queryByRole("group", { name: "Map appearance" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Contours" })).toBeVisible();
    expect(viewer.scene.globe).toMatchObject({ enableLighting: true });
    expect(viewer.imageryLayers.get()).toMatchObject({ saturation: 1, brightness: 1 });
    expect(viewer.scene.verticalExaggeration).toBe(2);
    expect(screen.getByRole("button", { name: "Flood water level" })).toBeVisible();
    expect(screen.queryByRole("tablist")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Sun timezone")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Play day" })).not.toBeInTheDocument();
    const slider = screen.getByRole("slider", { name: "Sun time of day" });
    const initialTime = viewer.clock.currentTime;
    fireEvent.click(screen.getByRole("checkbox", { name: "Sun shadows" }));
    expect(viewer).toMatchObject({ shadows: false });
    expect(viewer.scene).toMatchObject({ globe: { enableLighting: false }, sun: { show: false }, light: expect.any(Cesium.DirectionalLight) });
    expect(useProjectStore.getState().terrainReliefEnabled).toBe(false);
    expect(slider).toBeDisabled();
    fireEvent.change(slider, { target: { value: "300" } });
    expect(viewer.clock.currentTime).toBe(initialTime);
    expect(viewer.imageryLayers.get()).toMatchObject({ saturation: 1, brightness: 1 });
    fireEvent.click(screen.getByRole("checkbox", { name: "Sun shadows" }));
    expect(viewer).toMatchObject({ shadows: true });
    expect(viewer.scene).toMatchObject({ globe: { enableLighting: true }, sun: { show: true }, light: expect.any(Cesium.SunLight) });
    expect(slider).toBeEnabled();
    fireEvent.change(slider, { target: { value: "720" } });
    const noon = viewer.clock.currentTime;
    fireEvent.change(slider, { target: { value: "780" } });
    expect(slider).toHaveAttribute("aria-valuetext", "13:00");
    expect(Date.parse(viewer.clock.currentTime) - Date.parse(noon)).toBe(3600000);
    expect(viewer.clock.shouldAnimate).toBe(false);
  });

  it("can enable buildings while terrain is off and leaves buildings on when terrain is toggled", () => {
    useProjectStore.getState().setLayers({ terrain: false, tiles3d: false });
    const { viewer, Cesium } = scene();
    render(<SunStudyControls viewer={viewer as unknown as import("cesium").Viewer} Cesium={Cesium as unknown as typeof import("cesium")} longitude={77} latitude={12} buildingsAvailable terrainAvailable={false} />);
    fireEvent.click(screen.getByRole("button", { name: "Map environment" }));
    const terrain = screen.getByRole("button", { name: "Terrain elevation" });
    const buildings = screen.getByRole("button", { name: "Global 3D buildings" });
    fireEvent.click(buildings);
    expect(terrain).toHaveAttribute("aria-pressed", "false");
    expect(buildings).toHaveAccessibleDescription("Site footprints");
    fireEvent.click(terrain);
    fireEvent.click(terrain);
    expect(terrain).toHaveAttribute("aria-pressed", "false");
    expect(buildings).toHaveAttribute("aria-pressed", "true");
  });

  it("makes loading failures visible on the Scene tab and supports retry", async () => {
    vi.mocked(api.get).mockRejectedValueOnce(new Error("Connection lost")).mockResolvedValue({ preferences: null });
    const { viewer, Cesium } = scene();
    render(<SunStudyControls viewer={viewer as unknown as import("cesium").Viewer} Cesium={Cesium as unknown as typeof import("cesium")} longitude={77} latitude={12} projectId={5} buildingsAvailable terrainAvailable />);
    fireEvent(window, new Event("geoai:open-scene-controls"));
    expect(await screen.findByRole("alert")).toHaveTextContent("Connection lost");
    fireEvent.click(screen.getByRole("button", { name: "Retry settings" }));
    await waitFor(() => expect(api.get).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(screen.queryByRole("alert")).not.toBeInTheDocument());
  });
});

