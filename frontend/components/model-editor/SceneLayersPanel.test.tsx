import { useState } from "react";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import SceneLayersPanel from "./SceneLayersPanel";
import type { EditableModelEditor } from "@/hooks/useEditableModelEditor";
import type { EditableModelComponent, EditableModelDocument } from "@/lib/types";
import { useProjectStore } from "@/stores/projectStore";

afterEach(cleanup);
beforeEach(() => {
  useProjectStore.getState().resetViewportInspection();
});

const mkComp = (id: string, name: string, category: string, visible = true): EditableModelComponent => ({
  id,
  parent_id: null,
  name,
  category,
  visible,
  locked: false,
  geometry: { kind: "box", size: [1, 1, 2] },
  transform: { position: [0, 0, 0], rotation_deg: [0, 0, 0], scale: [1, 1, 1] },
  material: { name: "Concept", color: "#808080", roughness: 0.5, metalness: 0 },
});

function Harness({ projectId = 1, pending = false }: { projectId?: number; pending?: boolean }) {
  const [doc, setDoc] = useState<EditableModelDocument>({
    schema_version: 1,
    project_id: 1,
    scenario_id: 1,
    project_type: "building",
    units: "metric",
    origin: { lng: 0, lat: 0, elevation_m: 0, heading_deg: 0 },
    generator_parameters: {},
    metadata: { source: "test", frame: "local_enu_meters" },
    components: [
      mkComp("a", "column-nw", "columns", true),
      mkComp("b", "column-se", "columns", false),
      mkComp("c", "pile-1", "piles", true),
      mkComp("d", "cage-1", "rebar_cages", true),
      mkComp("e", "slab-1", "slabs", true),
      mkComp("f", "facade-1", "glazing", true),
    ],
  });
  const [dirty, setDirty] = useState(false);
  const [selectedIds, selectMany] = useState(["a"]);
  const commitSpy = (next: EditableModelDocument) => {
    setDirty(true);
    setDoc(next);
  };
  return (
    <div data-dirty={String(dirty)}>
      <SceneLayersPanel
        editor={{
          document: { ...doc, project_id: projectId },
          inspectorPending: pending,
          selectedIds,
          commit: commitSpy,
          selectMany,
          select: (id: string) => selectMany([id]),
          dirty,
        } as unknown as EditableModelEditor}
      />
    </div>
  );
}

it("groups layers into the 5 canonical engineering tiers and supports search & restore", () => {
  render(<Harness />);
  expect(screen.getByLabelText("Subsurface & Foundation folder")).toBeInTheDocument();
  expect(screen.getByLabelText("Primary Structural Core folder")).toBeInTheDocument();
  expect(screen.getByLabelText("Internal Structural Detail folder")).toBeInTheDocument();
  expect(screen.getByLabelText("Decks & Slabs folder")).toBeInTheDocument();
  expect(screen.getByLabelText("Outer Envelope & Finishes folder")).toBeInTheDocument();

  fireEvent.change(screen.getByLabelText("Search scene components"), { target: { value: "Column NW" } });
  expect(screen.getByRole("button", { name: "Column NW" })).toBeVisible();
  fireEvent.change(screen.getByLabelText("Search scene components"), { target: { value: "" } });

  fireEvent.change(screen.getByLabelText("Component filter"), { target: { value: "selected" } });
  expect(screen.queryByRole("button", { name: "Column SE" })).toBeNull();
  fireEvent.change(screen.getByLabelText("Component filter"), { target: { value: "all" } });

  fireEvent.click(screen.getByRole("button", { name: "Hide Column NW" }));
  expect(screen.getByText("4/6")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Restore previous visibility" }));
  expect(screen.getByText("5/6")).toBeVisible();
});

it("supports quick presets (Hide Envelope, Isolate Structural Core, Foundation + Rebar) and display-only X-Ray toggle", () => {
  const view = render(<Harness />);
  const xrayBtn = screen.getByRole("button", { name: "X-Ray" });
  fireEvent.click(xrayBtn);
  expect(useProjectStore.getState().xrayMode).toBe("concrete");
  // Display X-Ray must never mark the editable document dirty
  expect(view.container.firstElementChild).toHaveAttribute("data-dirty", "false");

  fireEvent.click(screen.getByText("Options", { exact: true }));
  fireEvent.click(screen.getByRole("button", { name: "Hide Envelope" }));
  expect(screen.getByText("4/6")).toBeVisible();
  fireEvent.click(screen.getByText("Options", { exact: true }));
  fireEvent.click(screen.getByRole("button", { name: "Foundation + Rebar" }));
  expect(screen.getByText("2/6")).toBeVisible();
});

it("isolates and restores through inspector events without revealing originally hidden components", () => {
  render(<Harness />);
  fireEvent(window, new CustomEvent("geoai:layer-action", { detail: "isolate" }));
  expect(screen.getByText("1/6")).toBeVisible();
  fireEvent(window, new CustomEvent("geoai:layer-action", { detail: "restore" }));
  expect(screen.getByText("5/6")).toBeVisible();
});

it("does not reuse a visibility snapshot in another project with matching object IDs", () => {
  const view = render(<Harness projectId={1} />);
  fireEvent(window, new CustomEvent("geoai:layer-action", { detail: "isolate" }));
  expect(screen.getByRole("button", { name: "Restore previous visibility" })).toBeInTheDocument();
  view.rerender(<Harness projectId={2} />);
  expect(screen.queryByRole("button", { name: "Restore previous visibility" })).toBeNull();
});

it("preserves inspector drafts by rejecting conflicting layer mutations", () => {
  const commit = vi.fn();
  render(
    <SceneLayersPanel
      editor={{
        document: { project_id: 1, scenario_id: 1, components: [mkComp("a", "column-nw", "columns", true)] },
        inspectorPending: true,
        selectedIds: ["a"],
        commit,
        selectMany: vi.fn(),
        select: vi.fn(),
        dirty: false,
      } as unknown as EditableModelEditor}
    />,
  );
  fireEvent(window, new CustomEvent("geoai:layer-action", { detail: "hide" }));
  fireEvent.click(screen.getByRole("button", { name: "Hide Column NW" }));
  expect(commit).not.toHaveBeenCalled();
  expect(screen.getByRole("status")).toHaveTextContent("Finish pending edits before changing layers.");
});

it("renders safely when a component omits material metadata", () => {
  const noMat = {
    ...mkComp("no-mat", "bracing-1", "bracing", true),
    material: null,
  } as unknown as EditableModelComponent;
  render(
    <SceneLayersPanel
      editor={{
        document: {
          schema_version: 1,
          project_id: 1,
          scenario_id: 1,
          project_type: "building",
          units: "metric",
          origin: { lng: 0, lat: 0, elevation_m: 0, heading_deg: 0 },
          generator_parameters: {},
          metadata: { source: "test", frame: "local_enu_meters" },
          components: [noMat],
        },
        inspectorPending: false,
        selectedIds: [],
        commit: vi.fn(),
        selectMany: vi.fn(),
        select: vi.fn(),
        dirty: false,
      } as unknown as EditableModelEditor}
    />,
  );
  expect(screen.getByRole("button", { name: "Bracing 1" })).toBeVisible();
});

it("keeps editor.dirty === false and never calls commit on display-only visibility toggles or renderResolution changes", () => {
  const commit = vi.fn();
  const doc: EditableModelDocument = {
    schema_version: 1,
    project_id: 1,
    scenario_id: 1,
    project_type: "building",
    units: "metric",
    origin: { lng: 0, lat: 0, elevation_m: 0, heading_deg: 0 },
    generator_parameters: {},
    metadata: { source: "test", frame: "local_enu_meters" },
    components: [
      mkComp("a", "column-nw", "columns", true),
      mkComp("b", "beam-1", "beams", true),
    ],
  };
  render(
    <SceneLayersPanel
      editor={{
        document: doc,
        inspectorPending: false,
        selectedIds: ["a"],
        commit,
        selectMany: vi.fn(),
        select: vi.fn(),
        dirty: false,
      } as unknown as EditableModelEditor}
    />,
  );

  fireEvent.click(screen.getByRole("button", { name: "Hide Column NW" }));
  expect(useProjectStore.getState().hiddenComponentIds).toContain("a");
  expect(useProjectStore.getState().componentVisibilityOverrides.a).toBe(false);
  expect(commit).not.toHaveBeenCalled();

  fireEvent(window, new CustomEvent("geoai:layer-action", { detail: "isolate" }));
  expect(useProjectStore.getState().componentVisibilityOverrides).toEqual({ a: true, b: false });
  expect(commit).not.toHaveBeenCalled();

  fireEvent(window, new CustomEvent("geoai:layer-action", { detail: "restore" }));
  expect(commit).not.toHaveBeenCalled();

  const resSelect = screen.getByLabelText("Viewport render resolution");
  fireEvent.change(resSelect, { target: { value: "simplified" } });
  expect(useProjectStore.getState().renderResolution).toBe("simplified");
  fireEvent.change(resSelect, { target: { value: "standard" } });
  expect(useProjectStore.getState().renderResolution).toBe("standard");
  expect(commit).not.toHaveBeenCalled();
});
