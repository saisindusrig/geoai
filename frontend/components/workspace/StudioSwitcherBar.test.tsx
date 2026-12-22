import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import StudioSwitcherBar from "./StudioSwitcherBar";
import * as siteAssistant from "@/lib/site-assistant";
import { useProjectStore } from "@/stores/projectStore";

vi.mock("@/lib/toast", () => ({
  toast: vi.fn(),
}));

describe("StudioSwitcherBar", () => {
  beforeEach(() => {
    useProjectStore.getState().resetStudioState();
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("switches across all 4 studios (architecture -> structural -> mepf -> civil)", () => {
    render(<StudioSwitcherBar projectId={7} />);

    const expectedSequence: Array<{
      id: siteAssistant.StudioId;
      label: string;
      expectedViewport: siteAssistant.ViewportEngineMode;
    }> = [
      { id: "architecture", label: "Architecture", expectedViewport: "cad3d" },
      { id: "structural", label: "Structural", expectedViewport: "cad3d" },
      { id: "mepf", label: "MEPF", expectedViewport: "cad3d" },
      { id: "civil", label: "Civil & Infra", expectedViewport: "cesium" },
    ];

    for (const step of expectedSequence) {
      const tab = screen.getByRole("tab", { name: step.label });
      fireEvent.click(tab);
      expect(tab).toHaveAttribute("aria-selected", "true");
      expect(useProjectStore.getState().activeStudio).toBe(step.id);
      expect(useProjectStore.getState().viewportMode).toBe(step.expectedViewport);
    }
  });

  it("toggles viewport engine modes and drawer/DAG shortcuts", () => {
    render(<StudioSwitcherBar projectId={7} />);

    const modeButtons: Array<{ mode: siteAssistant.ViewportEngineMode; label: string }> = [
      { mode: "split_2d_3d", label: "2D + 3D Split" },
      { mode: "canvas_2d", label: "2D Sheet" },
      { mode: "cesium", label: "Earth/Site" },
      { mode: "cad3d", label: "3D Studio" },
    ];

    for (const opt of modeButtons) {
      const btn = screen.getByRole("button", { name: opt.label });
      fireEvent.click(btn);
      expect(btn).toHaveAttribute("aria-pressed", "true");
      expect(useProjectStore.getState().viewportMode).toBe(opt.mode);
    }

    fireEvent.click(screen.getByRole("button", { name: "DAG" }));
    expect(useProjectStore.getState().active2dViewKind).toBe("dag_graph");
    expect(useProjectStore.getState().viewportMode).toBe("split_2d_3d");

    const schedBtn = screen.getByRole("button", { name: "Schedules" });
    fireEvent.click(schedBtn);
    expect(useProjectStore.getState().studioDrawerOpen).toBe(true);
  });

  it("renders DAG stale propagation banner and dispatches Recalculate Downstream", async () => {
    useProjectStore.getState().setDirtyDagNodes([
      "structural_member_design",
      "mepf_thermal_loads_hap",
    ]);

    const onPropagate = vi.fn().mockResolvedValue(undefined);
    render(<StudioSwitcherBar projectId={11} onPropagate={onPropagate} />);

    const banner = screen.getByTestId("dag-dirty-banner");
    expect(banner).toHaveTextContent("2 stale DAG nodes");

    fireEvent.click(screen.getByRole("button", { name: "Recalculate Downstream" }));
    await waitFor(() => {
      expect(onPropagate).toHaveBeenCalledWith("arch_spatial_program_and_massing");
    });

    // Also verify default API propagation clears dirty nodes when onPropagate is omitted
    cleanup();
    const propagateSpy = vi.spyOn(siteAssistant, "propagateStudioMutation").mockResolvedValue({
      trigger_node: "arch_spatial_program_and_massing",
      trigger_studio: "architecture",
      dirty_nodes: [],
      affected_studios: ["structural", "mepf"],
      recalculated_nodes: ["structural_member_design", "mepf_thermal_loads_hap"],
      records: [],
    });

    render(<StudioSwitcherBar projectId={11} />);
    fireEvent.click(screen.getByRole("button", { name: "Recalculate Downstream" }));
    await waitFor(() => {
      expect(propagateSpy).toHaveBeenCalledWith(11, {
        trigger_node: "arch_spatial_program_and_massing",
        recalculate: true,
      });
    });
    expect(useProjectStore.getState().dirtyDagNodes).toEqual([]);
  });
});
