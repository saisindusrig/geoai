import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import Arch2DWorkbench, { project3DModelToCadOps } from "./Arch2DWorkbench";
import { computeFitCamera, ensureScreenStrokeContrast } from "./Arch2DCanvasEngine";
import CadCraftWasmPane from "./CadCraftWasmPane";
import UnifiedStudioViewport from "@/components/viewport/UnifiedStudioViewport";
import { createDefaultCadDocument } from "@/lib/arch-cad-kernel";
import { cad2dApi } from "@/lib/cad2d-api";
import { getLatestAssistantContext, publishAssistantContext } from "@/lib/site-assistant";
import { useProjectStore } from "@/stores/projectStore";
import type { EditableModelDocument } from "@/lib/types";

vi.mock("@/components/viewport/PrecisionCadViewport", () => ({
  default: () => <div data-testid="mock-precision-cad-viewport" />,
}));

vi.mock("@/components/map/MapViewerArea", () => ({
  default: () => <div data-testid="mock-map-viewer" />,
}));

vi.mock("@/components/workspace/LiveGenerationPreview", () => ({
  default: () => null,
}));

describe("Arch2DWorkbench & CadCraftWasmPane", () => {
  beforeAll(() => {
    class ResizeObserverStub {
      observe() {}
      unobserve() {}
      disconnect() {}
    }
    globalThis.ResizeObserver = ResizeObserverStub as unknown as typeof ResizeObserver;

    // Minimal Canvas2D context mock for jsdom
    HTMLCanvasElement.prototype.getContext = vi.fn(() => {
      const noop = () => {};
      return {
        save: noop,
        restore: noop,
        fillRect: noop,
        strokeRect: noop,
        clearRect: noop,
        beginPath: noop,
        closePath: noop,
        moveTo: noop,
        lineTo: noop,
        arc: noop,
        quadraticCurveTo: noop,
        fill: noop,
        stroke: noop,
        fillText: noop,
        translate: noop,
        rotate: noop,
        setTransform: noop,
        setLineDash: noop,
        fillStyle: "#ffffff",
        strokeStyle: "#000000",
        lineWidth: 1,
        font: "10px sans-serif",
        textAlign: "left",
        textBaseline: "alphabetic",
        globalAlpha: 1,
      } as unknown as CanvasRenderingContext2D;
    }) as unknown as typeof HTMLCanvasElement.prototype.getContext;
  });

  beforeEach(() => {
    useProjectStore.getState().resetStudioState();
    useProjectStore.getState().setSectionClipLine(null);

    const baseDoc = createDefaultCadDocument();
    vi.spyOn(cad2dApi, "getDocument").mockResolvedValue({
      project_id: 42,
      scenario_id: 1,
      revision_id: 1,
      journal_seq: 0,
      blob_sha256: "abc123",
      cad_etag: '"cad-42-0-abc123"',
      head_etag: '"rev-1-xyz"',
      drift_detected: false,
      locks: [],
      document: baseDoc,
    });
    vi.spyOn(cad2dApi, "listEngines").mockResolvedValue({
      project_id: 42,
      engines: [
        {
          engine_id: "ezdxf",
          label: "ezdxf Built-in Kernel",
          license: "MIT",
          available: true,
          builtin: true,
          supported_formats: ["dxf"],
          binary_path: null,
        },
        {
          engine_id: "freecad",
          label: "FreeCAD 1.0+ TechDraw",
          license: "LGPL-2.0-or-later",
          available: false,
          builtin: false,
          supported_formats: [],
          binary_path: null,
        },
      ],
    });
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    delete process.env.NEXT_PUBLIC_ARCH_CAD_WORKBENCH;
    delete (window as { struvoDesktop?: unknown }).struvoDesktop;
    URL.createObjectURL = vi.fn(() => "blob:mock");
    URL.revokeObjectURL = vi.fn();
  });

  it("renders CadCraftWasmPane as in-page canvas + Web Worker with ZERO iframes", () => {
    const doc = createDefaultCadDocument();
    const { container } = render(
      <CadCraftWasmPane doc={doc} onApplyDxfDiff={async () => {}} />,
    );
    expect(container.querySelector("iframe")).toBeNull();
    expect(screen.getByLabelText("CADCraft Web Worker Canvas")).toBeInTheDocument();
  });

  it("defaults to Print Light Mode, toggles Dark CAD Mode, and executes command bar with If-Match", async () => {
    const updatedDoc = createDefaultCadDocument();
    updatedDoc.walls = [
      {
        entity_id: "w-1",
        kind: "wall",
        layer: "A-WALL",
        start: [0, 0],
        end: [6.4, 0],
        thickness_m: 0.23,
        height_m: 3.2,
      },
    ];
    const applySpy = vi.spyOn(cad2dApi, "applyCommands").mockResolvedValue({
      project_id: 42,
      journal_seq: 1,
      cad_etag: '"cad-42-1-def456"',
      blob_sha256: "def456",
      applied_count: 1,
      created_ids: ["w-1"],
      modified_ids: [],
      deleted_ids: [],
      associative_updated_ids: [],
      document: updatedDoc,
    });

    render(<Arch2DWorkbench projectId={42} />);

    const workbench = screen.getByTestId("arch-2d-workbench");
    expect(workbench).toHaveAttribute("data-theme", "print-light");

    fireEvent.click(screen.getByTestId("arch-2d-theme-toggle"));
    expect(workbench).toHaveAttribute("data-theme", "print-light");
    expect(workbench).toHaveAttribute("data-sheet-preview", "white");

    // Wait for initial document fetch
    await waitFor(() => expect(cad2dApi.getDocument).toHaveBeenCalledWith(42));

    const cmdInput = screen.getByLabelText("CAD Command Line");
    fireEvent.change(cmdInput, { target: { value: "W 0,0 6.4,0" } });
    fireEvent.keyDown(cmdInput, { key: "Enter" });

    await waitFor(() => {
      expect(applySpy).toHaveBeenCalledWith(
        42,
        expect.objectContaining({
          commands: [
            expect.objectContaining({ op: "add_wall", start: [0, 0], end: [6.4, 0], thickness_m: 0.23 }),
          ],
        }),
        '"cad-42-0-abc123"',
      );
    });
  });

  it("syncs Section A-A cut line to projectStore.sectionClipLine and runs BIM Sync Preview -> Commit", async () => {
    const applySpy = vi.spyOn(cad2dApi, "applyCommands").mockResolvedValue({
      project_id: 42,
      journal_seq: 1,
      cad_etag: '"cad-42-1-sec"',
      blob_sha256: "sec",
      applied_count: 1,
      created_ids: ["sec-1"],
      modified_ids: [],
      deleted_ids: [],
      associative_updated_ids: [],
      document: createDefaultCadDocument(),
    });
    const previewSpy = vi.spyOn(cad2dApi, "previewBimSync").mockResolvedValue({
      project_id: 42,
      cad_etag: '"cad-42-0-abc123"',
      journal_seq: 0,
      verification_2d: { passed: true, errors: [] },
      wall_count: 4,
      curved_wall_count: 1,
      curved_tessellated_segments: 24,
      opening_count: 2,
      room_count: 1,
      approved_part_warnings: [],
      bim_qa_preview: { passed: true, summary: "All 6 gates passed" },
    });
    const commitSpy = vi.spyOn(cad2dApi, "commitBimSync").mockResolvedValue({
      status: "committed",
      project_id: 42,
      scenario_id: 1,
      revision_id: 5,
      revision_number: 5,
      cad_etag: '"cad-42-0-abc123"',
    });

    render(<Arch2DWorkbench projectId={42} />);
    await waitFor(() => expect(cad2dApi.getDocument).toHaveBeenCalled());

    // Select Section A-A tool and click two points on canvas
    fireEvent.click(screen.getByRole("button", { name: "Sec A-A (SEC)" }));
    const canvas = screen.getByTestId("arch-2d-canvas");
    fireEvent.pointerDown(canvas, { clientX: 100, clientY: 100, button: 0 });
    await waitFor(() => {});
    fireEvent.pointerDown(canvas, { clientX: 300, clientY: 100, button: 0 });

    await waitFor(() => {
      const clipLine = useProjectStore.getState().sectionClipLine;
      expect(clipLine).not.toBeNull();
      expect(clipLine?.active).toBe(true);
    });
    expect(applySpy).toHaveBeenCalled();

    // Preview BIM Sync -> Approve & Sync 3D
    fireEvent.click(screen.getByTestId("arch-2d-bim-preview-btn"));
    await waitFor(() => expect(previewSpy).toHaveBeenCalledWith(42));
    expect(screen.getByTestId("arch-2d-bim-preview-card")).toBeInTheDocument();

    fireEvent.click(screen.getByTestId("arch-2d-bim-commit-btn"));
    await waitFor(() => expect(commitSpy).toHaveBeenCalledWith(42, '"cad-42-1-sec"'));
  });

  it("mounts Arch2DWorkbench in UnifiedStudioViewport for architecture split/2D and falls back when disabled", async () => {
    const st = useProjectStore.getState();
    st.setActiveStudio("architecture");
    st.setViewportMode("canvas_2d");

    const mockProject = {
      id: 42,
      name: "Test Arch",
      project_type: "building",
      created_at: new Date().toISOString(),
    };

    const { rerender } = render(
      <UnifiedStudioViewport
        project={mockProject as never}
        editableModel={null}
      />,
    );

    await waitFor(() => {
      expect(screen.getByTestId("arch-2d-workbench")).toBeInTheDocument();
    });

    process.env.NEXT_PUBLIC_ARCH_CAD_WORKBENCH = "false";
    rerender(
      <UnifiedStudioViewport
        project={mockProject as never}
        editableModel={null}
      />,
    );
    expect(screen.getByTestId("studio-2d-canvas-pane")).toBeInTheDocument();
  });

  it("wires DesktopCad2DBridge { exportId, toolId }, 2D dirty assistant context, and cad2d_ghost_proposal overlay", async () => {
    const pickLocalTool = vi.fn(async () => ({ ok: true, toolId: "tool-uuid-1", fileName: "librecad.exe" }));
    const listLocalTools = vi.fn(async () => ({ ok: true, tools: [{ toolId: "tool-uuid-1", fileName: "librecad.exe" }] }));
    const openExportedFile = vi.fn(async () => ({ ok: true }));
    window.struvoDesktop = {
      cad2d: { pickLocalTool, listLocalTools, openExportedFile },
    };

    if (typeof URL.createObjectURL !== "function") {
      URL.createObjectURL = vi.fn(() => "blob:mock");
    } else {
      vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:mock");
    }
    if (typeof URL.revokeObjectURL !== "function") {
      URL.revokeObjectURL = vi.fn();
    } else {
      vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
    }

    vi.spyOn(cad2dApi, "exportSheet").mockResolvedValue({
      blob: new Blob(["DXF"], { type: "application/dxf" }),
      filename: "sheet-plan-0.dxf",
      mediaType: "application/dxf",
      engineId: "ezdxf",
      licenseName: "MIT",
      fileSha256: "abc",
      exportId: "exp-uuid-99",
    });

    // Seed 3D assistant context first
    publishAssistantContext({
      project_id: 42,
      revision_id: 7,
      selected_ids: ["col-1"],
      dirty: false,
    });

    render(<Arch2DWorkbench projectId={42} />);
    await waitFor(() => expect(cad2dApi.getDocument).toHaveBeenCalledWith(42));

    // Export DXF -> records exportId -> Open Export in Local CAD calls openExportedFile({ exportId, toolId })
    fireEvent.click(screen.getByRole("button", { name: "Export / Publish" }));
    fireEvent.click(screen.getByRole("menuitem", { name: /Export DXF/i }));
    await waitFor(() => expect(cad2dApi.exportSheet).toHaveBeenCalled());

    fireEvent.click(screen.getByRole("button", { name: "Export / Publish" }));
    fireEvent.click(screen.getByRole("menuitem", { name: /Open Export in Local CAD/i }));
    await waitFor(() => {
      expect(openExportedFile).toHaveBeenCalledWith({ exportId: "exp-uuid-99", toolId: "tool-uuid-1" });
    });

    // Simulate failed/pending command leaving 2D canvas dirty -> assistant context reflects dirty=true without clobbering revision_id
    vi.spyOn(cad2dApi, "applyCommands").mockRejectedValueOnce(new Error("Offline"));
    const cmdInput = screen.getByLabelText("CAD Command Line");
    fireEvent.change(cmdInput, { target: { value: "W 0,0 5,0" } });
    fireEvent.keyDown(cmdInput, { key: "Enter" });
    await waitFor(() => {
      expect(getLatestAssistantContext()).toMatchObject({
        project_id: 42,
        revision_id: 7,
        selected_ids: ["col-1"],
        dirty: true,
      });
    });

    // Dispatch cad2d_ghost_proposal -> renders non-overwriting ghost overlay banner
    act(() => {
      window.dispatchEvent(
        new CustomEvent("struvo:cad2d-ghost-proposal", {
          detail: {
            kind: "cad2d_ghost_proposal",
            proposalId: "ghost-1",
            title: "Add Partition Wall",
            proposedOps: [{ op: "add_wall", start: [1, 1], end: [4, 1], thickness_m: 0.15 }],
          },
        }),
      );
    });
    expect(await screen.findByText(/Ghost Proposal: Add Partition Wall/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Apply Ghost Ops" })).toBeInTheDocument();
  });

  it("auto-fits A3 sheet inside narrow split pane and projects 3D editableModel components into 2D ops", async () => {
    const doc = createDefaultCadDocument();
    const sheet = doc.sheets![0];
    const cam = computeFitCamera(sheet, doc, 436, 600);
    // A3 landscape 1:100 => 42m x 29.7m from (-8.4, -5.94) to (33.6, 23.76)
    expect(cam.centerX).toBeCloseTo(12.6, 2);
    expect(cam.centerY).toBeCloseTo(8.91, 2);
    expect(cam.pixelsPerMeter).toBeGreaterThan(7);
    expect(cam.pixelsPerMeter).toBeLessThan(11);

    const editableModel: EditableModelDocument = {
      schema_version: 1,
      project_id: 42,
      scenario_id: 1,
      project_type: "building",
      units: "metric",
      origin: { lng: 0, lat: 0, elevation_m: 0, heading_deg: 0 },
      generator_parameters: {},
      metadata: { source: "test", frame: "local_enu_meters" },
      components: [
        {
          id: "wall-1",
          parent_id: null,
          name: "Exterior North Wall",
          category: "wall",
          visible: true,
          locked: false,
          geometry: { kind: "box", size: [10, 0.25, 3.2] },
          transform: { position: [5, 0, 1.6], rotation_deg: [0, 0, 0], scale: [1, 1, 1] },
          material: { name: "concrete", color: "#94a3b8", roughness: 0.8, metalness: 0 },
        },
        {
          id: "col-1",
          parent_id: null,
          name: "Corner Column",
          category: "column",
          visible: true,
          locked: false,
          geometry: { kind: "cylinder", start: [0, 0, 0], end: [0, 0, 3.2], radius_m: 0.25 },
          transform: { position: [0, 0, 0], rotation_deg: [0, 0, 0], scale: [1, 1, 1] },
          material: { name: "concrete", color: "#64748b", roughness: 0.7, metalness: 0 },
        },
        {
          id: "slab-1",
          parent_id: null,
          name: "Ground Slab",
          category: "slab",
          visible: true,
          locked: false,
          geometry: { kind: "box", size: [10, 8, 0.2] },
          transform: { position: [5, 4, 0], rotation_deg: [0, 0, 0], scale: [1, 1, 1] },
          material: { name: "concrete", color: "#cbd5e1", roughness: 0.9, metalness: 0 },
        },
      ],
    };

    const ops = project3DModelToCadOps(editableModel, sheet.sheet_id);
    expect(ops).toHaveLength(3);
    expect(ops[0]).toMatchObject({ op: "add_wall", layer: "A-WALL", thickness_m: 0.25 });
    expect(ops[1]).toMatchObject({ op: "add_circle", layer: "A-GRID", radius_m: 0.25 });
    expect(ops[2]).toMatchObject({ op: "add_polyline", layer: "A-GRID", closed: true });

    const populatedDoc = createDefaultCadDocument();
    populatedDoc.walls = [
      {
        entity_id: "w-proj-1",
        kind: "wall",
        layer: "A-WALL",
        start: [0, 0],
        end: [10, 0],
        thickness_m: 0.25,
        height_m: 3.2,
      },
    ];
    const applySpy = vi.spyOn(cad2dApi, "applyCommands").mockResolvedValue({
      project_id: 42,
      journal_seq: 1,
      cad_etag: '"cad-42-1-proj"',
      blob_sha256: "proj",
      applied_count: 3,
      created_ids: ["w-proj-1", "c-proj-1", "p-proj-1"],
      modified_ids: [],
      deleted_ids: [],
      associative_updated_ids: [],
      document: populatedDoc,
    });

    render(<Arch2DWorkbench projectId={42} editableModel={editableModel} />);
    await waitFor(() => expect(cad2dApi.getDocument).toHaveBeenCalledWith(42));

    expect(screen.getByTestId("arch-2d-empty-project3d-card")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("arch-2d-project-3d-btn"));

    await waitFor(() => {
      expect(applySpy).toHaveBeenCalledWith(
        42,
        expect.objectContaining({ commands: ops, refresh_topology: true }),
        '"cad-42-0-abc123"',
      );
    });

    await waitFor(() => {
      expect(screen.queryByTestId("arch-2d-empty-project3d-card")).toBeNull();
    });

    // Zoom to Fit button and ZE command
    fireEvent.click(screen.getByTestId("arch-2d-zoom-fit-btn"));
    expect(screen.getByText("Zoomed to fit sheet extents")).toBeInTheDocument();

    const cmdInput = screen.getByLabelText("CAD Command Line");
    fireEvent.change(cmdInput, { target: { value: "ZE" } });
    fireEvent.keyDown(cmdInput, { key: "Enter" });
    expect(screen.getByText("Zoomed to fit sheet extents")).toBeInTheDocument();
  });

  it("supports temporary white-sheet preview across live device theme changes and clears on reopen", async () => {
    let matchesDark = true;
    const listeners = new Set<(e: MediaQueryListEvent) => void>();
    const origMatchMedia = window.matchMedia;
    window.matchMedia = vi.fn().mockImplementation((query: string) => ({
      matches: query.includes("dark") ? matchesDark : false,
      media: query,
      onchange: null,
      addEventListener: (_event: string, cb: (e: MediaQueryListEvent) => void) => listeners.add(cb),
      removeEventListener: (_event: string, cb: (e: MediaQueryListEvent) => void) => listeners.delete(cb),
      addListener: (cb: (e: MediaQueryListEvent) => void) => listeners.add(cb),
      removeListener: (cb: (e: MediaQueryListEvent) => void) => listeners.delete(cb),
      dispatchEvent: () => true,
    }));

    const emitDark = (next: boolean) => {
      matchesDark = next;
      const evt = { matches: next, media: "(prefers-color-scheme: dark)" } as MediaQueryListEvent;
      act(() => {
        listeners.forEach((cb) => cb(evt));
      });
    };

    const applySpy = vi.spyOn(cad2dApi, "applyCommands");
    try {
      const { unmount } = render(<Arch2DWorkbench projectId={42} />);
      await waitFor(() => expect(cad2dApi.getDocument).toHaveBeenCalledWith(42));

      const workbench = screen.getByTestId("arch-2d-workbench");
      const toggle = screen.getByTestId("arch-2d-theme-toggle");

      // Matches dark device on load
      expect(workbench).toHaveAttribute("data-theme", "dark-cad");
      expect(workbench).not.toHaveAttribute("data-sheet-preview");
      expect(toggle).toHaveTextContent("White Sheet");

      // Open white-sheet preview
      fireEvent.click(toggle);
      expect(workbench).toHaveAttribute("data-theme", "print-light");
      expect(workbench).toHaveAttribute("data-sheet-preview", "white");
      expect(toggle).toHaveTextContent("White Sheet Preview");

      // Switch device to light while preview is open, then close preview
      emitDark(false);
      expect(workbench).toHaveAttribute("data-theme", "print-light");
      fireEvent.click(toggle);
      expect(workbench).toHaveAttribute("data-theme", "print-light");
      expect(workbench).not.toHaveAttribute("data-sheet-preview");

      // Switch device back to dark and verify preview is not sticky
      emitDark(true);
      expect(workbench).toHaveAttribute("data-theme", "dark-cad");

      // Re-open preview, leave editor, and reopen editor: preview clears
      fireEvent.click(toggle);
      expect(workbench).toHaveAttribute("data-sheet-preview", "white");
      unmount();

      render(<Arch2DWorkbench projectId={42} />);
      await waitFor(() => expect(screen.getByTestId("arch-2d-workbench")).toBeInTheDocument());
      expect(screen.getByTestId("arch-2d-workbench")).toHaveAttribute("data-theme", "dark-cad");
      expect(screen.getByTestId("arch-2d-workbench")).not.toHaveAttribute("data-sheet-preview");

      // Preview never mutates the saved drawing
      expect(applySpy).not.toHaveBeenCalled();
    } finally {
      window.matchMedia = origMatchMedia;
    }
  });

  it("lifts very dark custom saved strokes for dark-mode contrast without changing light mode", () => {
    expect(ensureScreenStrokeContrast("#000000", true)).toBe("#F1F2F4");
    expect(ensureScreenStrokeContrast("#000", true)).toBe("#F1F2F4");
    expect(ensureScreenStrokeContrast("#0f172a", true)).toBe("#F1F2F4");
    expect(ensureScreenStrokeContrast("#000000", false)).toBe("#000000");
    // Preserve bright engineering and material colors
    expect(ensureScreenStrokeContrast("#dc2626", true)).toBe("#dc2626");
    expect(ensureScreenStrokeContrast("#75D4C5", true)).toBe("#75D4C5");
  });
});
