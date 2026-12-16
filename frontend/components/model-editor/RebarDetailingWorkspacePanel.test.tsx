import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { EditableModelEditor } from "@/hooks/useEditableModelEditor";
import { buildDetailingComponent } from "@/lib/detailing-catalog";
import { RebarDetailingWorkspacePanel } from "./RebarDetailingWorkspacePanel";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("RebarDetailingWorkspacePanel", () => {
  it("renders interactive BBS with shape SVG diagram, switches code profile, and selects 3D bar", () => {
    const bar = buildDetailingComponent({
      catalogId: "det.rebar.bent_l_u",
      componentId: "bar-l-1",
      variantId: "L-16",
      barMark: "L-101",
    });
    const selectMany = vi.fn();
    const editor = {
      document: {
        schema_version: "1.0",
        project_id: 1,
        scenario_id: 1,
        project_name: "BBS UI Test",
        origin: { lng: 0, lat: 0, elevation_m: 0, heading_deg: 0 },
        components: [bar],
      },
      selected: null,
      selectedIds: [],
      selectMany,
    } as unknown as EditableModelEditor;

    render(<RebarDetailingWorkspacePanel editor={editor} />);
    expect(screen.getByLabelText("Live Bar Bending Schedule")).toBeInTheDocument();
    expect(screen.getByText(/L-101/)).toBeInTheDocument();
    expect(screen.getByRole("img", { name: /Shape code 11/i })).toBeInTheDocument();

    const rowBtn = screen.getByTitle(/Click to select bars in 3D viewport/i);
    fireEvent.click(rowBtn);
    expect(selectMany).toHaveBeenCalledWith(["bar-l-1"]);

    const profileSelect = screen.getByLabelText("Detailing code profile") as HTMLSelectElement;
    fireEvent.change(profileSelect, { target: { value: "US_ACI318_25_CRSI_31" } });
    expect(profileSelect.value).toBe("US_ACI318_25_CRSI_31");

    fireEvent.click(screen.getByRole("button", { name: /Section & QC/i }));
    expect(screen.getByRole("img", { name: /Appendix A section cover/i })).toBeInTheDocument();
  });
});
