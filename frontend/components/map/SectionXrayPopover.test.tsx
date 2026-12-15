import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import SectionXrayPopover from "./SectionXrayPopover";
import {
  DCR_HEATMAP_AMBER,
  DCR_HEATMAP_CRIMSON,
  DCR_HEATMAP_EMERALD,
  dcrHeatmapHex,
  resolveComponentDcr,
  resolveComponentDisplayAlpha,
} from "@/lib/sandbox-cesium";
import type { EditableModelComponent } from "@/lib/types";
import { useProjectStore } from "@/stores/projectStore";

beforeEach(() => {
  useProjectStore.getState().resetViewportInspection();
});
afterEach(cleanup);

const baseComp = (category: string, material_family = "concrete"): EditableModelComponent => ({
  id: `id-${category}`,
  parent_id: null,
  name: category,
  category,
  material_family,
  visible: true,
  locked: false,
  geometry: { kind: "box", size: [1, 1, 1] },
  transform: { position: [0, 0, 0], rotation_deg: [0, 0, 0], scale: [1, 1, 1] },
  material: { name: category, color: "#94A3B8", roughness: 0.7, metalness: 0 },
});

describe("SectionXrayPopover & alpha rules", () => {
  it("toggles X-Ray Concrete and Ghost Envelope in frontend store without side effects", () => {
    render(<SectionXrayPopover boundsX={[-30, 30]} boundsZ={[-5, 25]} />);
    fireEvent.click(screen.getByRole("button", { name: "Section & X-Ray" }));
    fireEvent.click(screen.getByRole("button", { name: "X-Ray Concrete" }));
    expect(useProjectStore.getState().xrayMode).toBe("concrete");

    fireEvent.click(screen.getByRole("button", { name: "Ghost Envelope" }));
    expect(useProjectStore.getState().xrayMode).toBe("envelope");

    fireEvent.click(screen.getByRole("button", { name: "Reset Section & X-Ray" }));
    expect(useProjectStore.getState().xrayMode).toBe("off");
  });

  it("emits instant ghost preview while sliding Z-slice and commits viewportClip on pointerUp", () => {
    const onPreview = vi.fn();
    render(<SectionXrayPopover boundsX={[-30, 30]} boundsZ={[-5, 25]} onPreviewClipChange={onPreview} />);
    fireEvent.click(screen.getByRole("button", { name: "Section & X-Ray" }));

    expect(screen.queryByRole("slider", { name: "Cut position" })).not.toBeInTheDocument();
    const directions = within(screen.getByRole("group", { name: "Section cutaway direction" }));
    fireEvent.click(directions.getByRole("button", { name: "Horizontal" }));
    const zSlider = screen.getByRole("slider", { name: "Cut position" });
    fireEvent.change(zSlider, { target: { value: "8.5" } });
    expect(onPreview).toHaveBeenCalledWith({ mode: "horizontal", value: 8.5, size: 50 });

    fireEvent.pointerUp(zSlider);
    expect(useProjectStore.getState().viewportClip).toEqual({ mode: "horizontal", value: 8.5, size: 50 });
    expect(onPreview).toHaveBeenLastCalledWith(null);

    fireEvent.click(directions.getByRole("button", { name: "Vertical" }));
    expect(useProjectStore.getState().viewportClip).toMatchObject({ mode: "vertical", value: 0 });
    expect(screen.getByRole("slider", { name: "Cut position" })).toHaveAttribute("min", "-30");
    fireEvent.click(directions.getByRole("button", { name: "Off" }));
    expect(useProjectStore.getState().viewportClip.mode).toBe("off");
    expect(screen.queryByRole("slider", { name: "Cut position" })).not.toBeInTheDocument();
  });

  it("keeps rebar_cages opaque while making concrete translucent in X-Ray Concrete mode", () => {
    const pier = baseComp("piers", "concrete");
    const rebar = baseComp("rebar_cages", "rebar");
    const facade = baseComp("glazing", "glazing");

    expect(resolveComponentDisplayAlpha(pier, false, "concrete")).toBeCloseTo(0.22);
    expect(resolveComponentDisplayAlpha(rebar, false, "concrete")).toBe(1.0);
    expect(resolveComponentDisplayAlpha(facade, false, "envelope")).toBeCloseTo(0.15);
    expect(resolveComponentDisplayAlpha(pier, false, "envelope")).toBe(1.0);
  });

  it("toggles display-only Structural Utilization Heatmap without mutating editor dirty state and maps FEA DCR thresholds", () => {
    render(<SectionXrayPopover boundsX={[-30, 30]} boundsZ={[-5, 25]} />);
    fireEvent.click(screen.getByRole("button", { name: "Section & X-Ray" }));

    expect(useProjectStore.getState().utilizationHeatmapEnabled).toBe(false);
    const toggleBtn = screen.getByRole("button", { name: /FEA DCR Heatmap/i });
    fireEvent.click(toggleBtn);
    expect(useProjectStore.getState().utilizationHeatmapEnabled).toBe(true);
    expect(screen.getByLabelText("FEA DCR color legend")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Reset Section & X-Ray" }));
    expect(useProjectStore.getState().utilizationHeatmapEnabled).toBe(false);

    // DCR color bands: 0.0-0.70 emerald, 0.70-0.95 amber, > 0.95 crimson
    expect(dcrHeatmapHex(0.0)).toBe(DCR_HEATMAP_EMERALD);
    expect(dcrHeatmapHex(0.70)).toBe(DCR_HEATMAP_EMERALD);
    expect(dcrHeatmapHex(0.71)).toBe(DCR_HEATMAP_AMBER);
    expect(dcrHeatmapHex(0.95)).toBe(DCR_HEATMAP_AMBER);
    expect(dcrHeatmapHex(0.96)).toBe(DCR_HEATMAP_CRIMSON);

    // Telemetry resolution from metadata.dcr, metadata.governing_dcr, and BIM CodeUtilizationRatio
    const compWithMeta: EditableModelComponent = {
      ...baseComp("columns", "steel"),
      metadata: { dcr: 0.62 },
    };
    const compWithGov: EditableModelComponent = {
      ...baseComp("beams", "steel"),
      metadata: { governing_dcr: 0.88 },
    };
    const compWithBim: EditableModelComponent = {
      ...baseComp("braces", "steel"),
      universal: {
        catalog_id: "str_steel_hollow_section",
        variant_id: "SHS-150X150X6",
        bim: { properties: { CodeUtilizationRatio: 1.08 } },
      } as unknown as EditableModelComponent["universal"],
    };
    expect(resolveComponentDcr(compWithMeta)).toBe(0.62);
    expect(resolveComponentDcr(compWithGov)).toBe(0.88);
    expect(resolveComponentDcr(compWithBim)).toBe(1.08);
    expect(resolveComponentDcr(baseComp("glazing", "glass"))).toBeNull();
  });
});
