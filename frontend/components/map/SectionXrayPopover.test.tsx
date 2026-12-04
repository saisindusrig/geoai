import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import SectionXrayPopover from "./SectionXrayPopover";
import { resolveComponentDisplayAlpha } from "@/lib/sandbox-cesium";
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

    const zSlider = screen.getByLabelText("Horizontal Z-slice");
    fireEvent.change(zSlider, { target: { value: "8.5" } });
    expect(onPreview).toHaveBeenCalledWith({ mode: "horizontal", value: 8.5, size: 50 });

    fireEvent.pointerUp(zSlider);
    expect(useProjectStore.getState().viewportClip).toEqual({ mode: "horizontal", value: 8.5, size: 50 });
    expect(onPreview).toHaveBeenLastCalledWith(null);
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
});
