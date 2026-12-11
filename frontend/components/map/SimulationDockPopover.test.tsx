import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import SimulationDockPopover, {
  resolveFreeboardBadge,
} from "@/components/map/SimulationDockPopover";
import { useProjectStore } from "@/stores/projectStore";

describe("4D Construction Sequencing, Flood HFL & Cut/Fill Grading", () => {
  beforeEach(() => {
    useProjectStore.getState().resetSimulation();
    useProjectStore.setState({
      constructionPhaseIndex: 5,
      floodEnabled: false,
      floodOffsetM: 2.5,
      floodFreeboardStatus: null,
      gradingPreviewEnabled: false,
      targetDatumOffsetM: 0,
      showCutFillHeatmap: true,
      gradingMetrics: null,
    });
  });

  afterEach(() => {
    cleanup();
    useProjectStore.getState().resetSimulation();
    useProjectStore.setState({ floodEnabled: false, gradingPreviewEnabled: false });
  });

  it("controls 4D sequencing stages, playback, and exit cleanly", async () => {
    render(<SimulationDockPopover hasPath />);
    await userEvent.click(screen.getByRole("button", { name: "Simulators" }));

    await userEvent.click(screen.getByRole("button", { name: "Start 4D Sequence" }));
    expect(useProjectStore.getState().simMode).toBe("4d");
    expect(useProjectStore.getState().isPlaying4D).toBe(true);
    expect(useProjectStore.getState().constructionPhaseIndex).toBe(0);

    const slider = screen.getByLabelText("4D Construction Stage");
    fireEvent.change(slider, { target: { value: "2" } });
    expect(useProjectStore.getState().constructionPhaseIndex).toBe(2);
    expect(screen.getByText("54% BOQ")).toBeTruthy();

    await userEvent.click(screen.getByRole("button", { name: /Stage 5/ }));
    await userEvent.click(screen.getByRole("button", { name: "Replay 4D" }));
    expect(useProjectStore.getState().constructionPhaseIndex).toBe(0);
    expect(useProjectStore.getState().isPlaying4D).toBe(true);

    await userEvent.click(screen.getByRole("button", { name: "Exit 4D" }));
    expect(useProjectStore.getState().simMode).toBe("none");
    expect(useProjectStore.getState().isPlaying4D).toBe(false);
    expect(slider).toHaveValue("5");
  });

  it("formats Bridge Soffit Freeboard badges and controls Flood HFL & Cut/Fill tabs", async () => {
    expect(resolveFreeboardBadge(2.1).tone).toBe("safe");
    expect(resolveFreeboardBadge(0.8).tone).toBe("warning");
    expect(resolveFreeboardBadge(-0.45).tone).toBe("danger");

    render(<SimulationDockPopover hasPath />);
    await userEvent.click(screen.getByRole("button", { name: "Simulators" }));

    await userEvent.click(screen.getByRole("button", { name: "Flood HFL" }));
    await userEvent.click(screen.getByRole("button", { name: "+5.5 m" }));
    expect(useProjectStore.getState().floodEnabled).toBe(true);
    expect(useProjectStore.getState().floodOffsetM).toBe(5.5);

    act(() => {
      useProjectStore.getState().setFloodFreeboardStatus({
        freeboardM: 0.75,
        waterElevationM: 905.5,
        soffitElevationM: 906.25,
      });
    });
    expect(screen.getByRole("status", { name: "Bridge Freeboard Status" }).textContent).toContain(
      "Freeboard: +0.75 m (Low Clearance Warning)",
    );

    await userEvent.click(screen.getByRole("button", { name: "Cut & Fill" }));
    await userEvent.click(screen.getByRole("checkbox", { name: "Show grading preview" }));
    expect(useProjectStore.getState().gradingPreviewEnabled).toBe(true);

    const datumSlider = screen.getByLabelText("Target Grading Datum Offset");
    fireEvent.change(datumSlider, { target: { value: "2.4" } });
    expect(useProjectStore.getState().targetDatumOffsetM).toBe(2.4);

    act(() => {
      useProjectStore.getState().setGradingMetrics({
        cutM3: 1250,
        fillM3: 840,
        netBalanceM3: 410,
        datumM: 902.4,
      });
    });
    const balance = screen.getByRole("status", { name: "Earthwork Cut Fill Balance" });
    expect(balance.textContent).toContain("1,250 m³");
    expect(balance.textContent).toContain("840 m³");
  });
});
