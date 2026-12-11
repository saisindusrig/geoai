import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import GisLayersPopover from "@/components/map/GisLayersPopover";
import SectionXrayPopover from "@/components/map/SectionXrayPopover";
import { useProjectStore } from "@/stores/projectStore";

describe("Subsurface & GIS display controls", () => {
  beforeEach(() => {
    useProjectStore.setState({
      groundOpacity: 1.0,
      context3dMode: "off",
      satelliteLayer: "none",
      satelliteOpacity: 0.75,
      xrayMode: "off",
    });
  });

  afterEach(() => {
    cleanup();
    useProjectStore.setState({
      groundOpacity: 1.0,
      context3dMode: "off",
      satelliteLayer: "none",
      satelliteOpacity: 0.75,
      xrayMode: "off",
    });
  });

  it("clamps groundOpacity and satelliteOpacity and resets inspection cleanly", () => {
    const store = useProjectStore.getState();
    expect(store.groundOpacity).toBe(1.0);
    expect(store.context3dMode).toBe("off");
    expect(store.satelliteLayer).toBe("none");
    expect(store.satelliteOpacity).toBe(0.75);

    store.setGroundOpacity(0.02);
    expect(useProjectStore.getState().groundOpacity).toBe(0.1);

    store.setGroundOpacity(1.5);
    expect(useProjectStore.getState().groundOpacity).toBe(1);

    store.setGroundOpacity(0.28);
    store.setXrayMode("concrete");
    useProjectStore.getState().resetViewportInspection();
    expect(useProjectStore.getState().groundOpacity).toBe(1.0);
    expect(useProjectStore.getState().xrayMode).toBe("off");

    store.setSatelliteOpacity(2.0);
    expect(useProjectStore.getState().satelliteOpacity).toBe(1);
    store.setSatelliteOpacity(-1);
    expect(useProjectStore.getState().satelliteOpacity).toBe(0);
  });

  it("adjusts ground opacity and returns underground view to solid ground from the slider", async () => {
    render(<SectionXrayPopover boundsX={[-20, 20]} boundsZ={[-10, 20]} />);
    await userEvent.click(screen.getByRole("button", { name: "Section & X-Ray" }));

    expect(screen.queryByRole("button", { name: "Inspect Piles / Subsurface" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Solid ground" })).not.toBeInTheDocument();
    const slider = screen.getByRole("slider", { name: "Ground Opacity (Subsurface)" });
    fireEvent.change(slider, { target: { value: "0.45" } });
    expect(useProjectStore.getState().groundOpacity).toBe(0.45);
    fireEvent.change(slider, { target: { value: "1" } });
    act(() => useProjectStore.getState().toggleUndergroundView());
    expect(slider).toHaveAttribute("aria-valuetext", "Auto");
    fireEvent.change(slider, { target: { value: "1" } });
    expect(useProjectStore.getState().undergroundView).toBe(false);
    expect(useProjectStore.getState().groundOpacity).toBe(1);
  });

  it("supports Reality Capture 3DGS / LiDAR controls and Drone DEM tab in GisLayersPopover", async () => {
    render(<GisLayersPopover projectId={16} centerLat={12.9716} centerLng={77.5946} />);
    await userEvent.click(screen.getByRole("button", { name: "Reality Capture & DEM" }));

    const urlInput = screen.getByLabelText("3D Tileset URL");
    await userEvent.type(urlInput, "https://example.com/splats/tileset.json");
    await userEvent.click(screen.getByRole("button", { name: "Load" }));

    let rc = useProjectStore.getState().realityCapture;
    expect(rc.enabled).toBe(true);
    expect(rc.tilesetUrl).toBe("https://example.com/splats/tileset.json");
    expect(rc.anchorLat).toBe(12.9716);
    expect(rc.anchorLng).toBe(77.5946);

    await userEvent.click(screen.getByRole("button", { name: "Local file" }));
    expect(useProjectStore.getState().realityCapture).toMatchObject({ enabled: true, sourceType: "tileset" });
    await userEvent.click(screen.getByRole("button", { name: "3D Tiles URL" }));

    const pointSlider = screen.getByLabelText("LiDAR Point Size");
    fireEvent.change(pointSlider, { target: { value: "6" } });
    await userEvent.click(screen.getByRole("button", { name: "Elevation Height Ramp" }));

    rc = useProjectStore.getState().realityCapture;
    expect(rc.pointSize).toBe(6);
    expect(rc.colorMode).toBe("elevation");

    await userEvent.click(screen.getByRole("button", { name: "Drone DEM" }));
    expect(screen.getByText(/Upload GeoTIFF/i)).toBeTruthy();
  });
});
