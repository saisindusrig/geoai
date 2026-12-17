import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { EditableModelEditor } from "@/hooks/useEditableModelEditor";
import ComponentBrowserPanel from "./ComponentBrowserPanel";

function makeEditor() {
  return {
    document: {
      schema_version: "1.0",
      project_id: 1,
      scenario_id: 1,
      project_name: "Browser Test",
      origin: { lng: 0, lat: 0, elevation_m: 0, heading_deg: 0 },
      components: [],
    },
    selected: null,
    selectedIds: [],
    saving: false,
    loading: false,
    loadError: null,
    insertUniversalComponents: vi.fn(() => true),
    replaceHardwareComponent: vi.fn(() => true),
    duplicateSelected: vi.fn(),
  } as unknown as EditableModelEditor;
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("ComponentBrowserPanel", () => {
  it("filters hardware items and inserts a single fastener and a bolted plate assembly", () => {
    const editor = makeEditor();
    render(<ComponentBrowserPanel editor={editor} />);

    fireEvent.click(screen.getByRole("button", { name: /Insert Single/i }));
    expect(editor.insertUniversalComponents).toHaveBeenCalledTimes(1);
    const firstArg = vi.mocked(editor.insertUniversalComponents).mock.calls[0][0];
    expect(firstArg).toHaveLength(1);
    expect(firstArg[0].universal?.identity.catalog_id).toBe("hw.bolt.hsfg_hex");

    fireEvent.click(screen.getByText(/Array Placement & Bolted Plate Assembly/i));
    fireEvent.click(screen.getByRole("button", { name: /Insert Bolted Plate Assembly/i }));
    expect(editor.insertUniversalComponents).toHaveBeenCalledTimes(2);
    const asmArg = vi.mocked(editor.insertUniversalComponents).mock.calls[1][0];
    expect(asmArg).toHaveLength(17);
  });

  it("switches to Coverage Registry mode and searches across all 775 entries", () => {
    render(<ComponentBrowserPanel editor={makeEditor()} />);
    fireEvent.click(screen.getByRole("button", { name: /Coverage Registry/i }));
    expect(screen.getByText("476")).toBeInTheDocument();
    const search = screen.getByLabelText("Search component library");
    fireEvent.change(search, { target: { value: "cable-stayed" } });
    expect(screen.getAllByText(/Cable-Stayed/i).length).toBeGreaterThanOrEqual(1);
  });

  it("switches to Rebar & PT mode, inserts detailing items, and renders live BBS rollup", () => {
    const editor = makeEditor();
    render(<ComponentBrowserPanel editor={editor} />);
    fireEvent.click(screen.getByRole("button", { name: /Rebar & PT/i }));
    fireEvent.click(screen.getByRole("button", { name: /Insert Detailing Component/i }));
    expect(editor.insertUniversalComponents).toHaveBeenCalledTimes(1);
    expect(screen.getByLabelText("Live Bar Bending Schedule")).toBeInTheDocument();
  });

  it("switches to Terrain & Found mode, adjusts ground opacity and section cut, and inserts geotech items", () => {
    const editor = makeEditor();
    render(<ComponentBrowserPanel editor={editor} />);
    fireEvent.click(screen.getByRole("button", { name: /Terrain & Found/i }));
    const slider = screen.getByLabelText("Ground opacity slider");
    fireEvent.change(slider, { target: { value: "0.35" } });
    fireEvent.click(screen.getByRole("button", { name: /Section V/i }));
    fireEvent.click(screen.getByRole("button", { name: /Insert Geotech Component/i }));
    expect(editor.insertUniversalComponents).toHaveBeenCalledTimes(1);
  });

  it("switches to Structural Frame mode and inserts structural sections", () => {
    const editor = makeEditor();
    render(<ComponentBrowserPanel editor={editor} />);
    fireEvent.click(screen.getByRole("button", { name: /Structural Frame/i }));
    expect(screen.getByLabelText("Structural system preset")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Insert Structural Section/i }));
    expect(editor.insertUniversalComponents).toHaveBeenCalledTimes(1);
    const inserted = vi.mocked(editor.insertUniversalComponents).mock.calls[0][0];
    expect(inserted[0].universal?.identity.catalog_id).toBe("str_steel_i_section");
  });

  it("switches to Arch & Envelope mode and inserts architectural components", () => {
    const editor = makeEditor();
    render(<ComponentBrowserPanel editor={editor} />);
    fireEvent.click(screen.getByRole("button", { name: /Arch & Envelope/i }));
    expect(screen.getByLabelText("Architectural building preset")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Insert Architectural Component/i }));
    expect(editor.insertUniversalComponents).toHaveBeenCalledTimes(1);
    const inserted = vi.mocked(editor.insertUniversalComponents).mock.calls[0][0];
    expect(inserted[0].universal?.identity.catalog_id).toBe("arch_masonry_cavity_wall");
  });

  it("switches to MEPF & Smart mode and inserts MEPF components", () => {
    const editor = makeEditor();
    render(<ComponentBrowserPanel editor={editor} />);
    fireEvent.click(screen.getByRole("button", { name: /MEPF & Smart/i }));
    expect(screen.getByLabelText("MEPF floor count")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Insert MEPF Component/i }));
    expect(editor.insertUniversalComponents).toHaveBeenCalledTimes(1);
    const inserted = vi.mocked(editor.insertUniversalComponents).mock.calls[0][0];
    expect(inserted[0].universal?.identity.catalog_id).toBe("mep_hvac_duct_rect");
  });
});
