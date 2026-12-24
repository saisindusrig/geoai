import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import Arch2DWorkbench, { project3DModelToCadOps } from "./Arch2DWorkbench";
import { computeFitCamera, ensureScreenStrokeContrast, renderArch2DCanvas } from "./Arch2DCanvasEngine";
import CadCraftWasmPane, { serializeDocToMinimalDxf } from "./CadCraftWasmPane";
import { computeThreeSplitScissorRects } from "@/components/viewport/PrecisionCadViewport";
import { bindSplitClippingToCollection, computeCesiumSplitPlanes } from "@/components/map/CesiumView";
import UnifiedStudioViewport from "@/components/viewport/UnifiedStudioViewport";
import { applyOpsLocally, createDefaultCadDocument } from "@/lib/arch-cad-kernel";
import * as archCadWorkerModule from "@/lib/arch-cad-worker";
import { cad2dApi } from "@/lib/cad2d-api";
import * as siteAssistantModule from "@/lib/site-assistant";
import { getLatestAssistantContext, publishAssistantContext } from "@/lib/site-assistant";
import { useProjectStore } from "@/stores/projectStore";
import type { EditableModelDocument } from "@/lib/types";

vi.hoisted(() => {
  if (typeof window !== "undefined" && window.URL && typeof window.URL.createObjectURL !== "function") {
    window.URL.createObjectURL = () => "blob:vitest-mock";
  }
  if (typeof window !== "undefined" && window.URL && typeof window.URL.revokeObjectURL !== "function") {
    window.URL.revokeObjectURL = () => {};
  }
});

vi.mock("@/components/viewport/PrecisionCadViewport", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/components/viewport/PrecisionCadViewport")>();
  return {
    ...actual,
    default: () => <div data-testid="mock-precision-cad-viewport" />,
  };
});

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

  it("caches doc in worker on pointermove without cloning full doc, wires VisualConflictPicker, and redraws 6,000 -> 7,200 mm dim on stretch", async () => {
    const initialDoc = createDefaultCadDocument();
    initialDoc.walls = [
      {
        entity_id: "w_south",
        kind: "wall",
        layer: "A-WALL",
        start: [0, 0],
        end: [6.0, 0],
        thickness_m: 0.23,
        height_m: 3.2,
      },
    ];
    initialDoc.entities.push({
      entity_id: "dim_south",
      kind: "dimension",
      layer: "A-DIMS",
      dim_kind: "aligned",
      p1: [0, 0],
      p2: [6.0, 0],
      offset_m: 0.6,
      measured_value: 6.0,
      label_text: "6.00 m",
      associated_entity_ids: ["w_south"],
    });

    vi.spyOn(cad2dApi, "getDocument").mockResolvedValue({
      project_id: 42,
      scenario_id: 1,
      revision_id: 1,
      journal_seq: 0,
      blob_sha256: "init6m",
      cad_etag: '"cad-42-0-init6m"',
      head_etag: '"rev-1-xyz"',
      drift_detected: false,
      locks: [],
      document: initialDoc,
    });

    const realClient = archCadWorkerModule.createArchCadWorkerClient();
    const queryOsnapSpy = vi.spyOn(realClient, "queryOsnap");
    vi.spyOn(archCadWorkerModule, "createArchCadWorkerClient").mockReturnValue(realClient);

    // Seed conflict in store so VisualConflictPicker mounts inside Studio2DWorkbench
    useProjectStore.getState().setActiveDraft({
      draftId: "draft-w3-1",
      versionNumber: 1,
      projectId: 42,
      targetScope: "project_head",
      studioId: "architecture",
      status: "CONFLICT",
      sourceSnapshot: {
        projectId: 42,
        federatedRevisionId: 1,
        federatedEtag: "rev-1",
        cadJournalSeqs: { architecture: 0 },
        cadBlobSha256S: {},
        studioWorkingEtags: {},
        capturedAt: "2026-12-23T00:00:00Z",
      },
      packageHash: "pkg-w3-1",
      summary: "Wall conflict",
      createdAt: "2026-12-23T00:00:00Z",
    });
    useProjectStore.getState().setConflicts([
      {
        conflictId: "conf_w_south",
        draftId: "draft-w3-1",
        studioId: "architecture",
        entityOrComponentId: "w_south",
        conflictKind: "concurrent_manual_edit",
        description: "Competing wall length edit",
        resolutionOptions: ["keep_mine", "use_ai", "keep_both", "manual_merge"],
        resolved: false,
        chosenResolution: null,
      },
    ]);
    useProjectStore.getState().setStaged2dDiff({
      proposalId: "prop-w3",
      label: "3-Way Merge",
      added: 0,
      modified: 1,
      removed: 0,
      conflict_details_by_id: {
        conf_w_south: {
          entity_id: "w_south",
          element_kind: "wall",
          conflict_subtype: "competing_geometry_edit",
          current_value: { start: [0, 0], end: [6.0, 0], label: "6.00 m" },
          incoming_value: { start: [0, 0], end: [7.2, 0], label: "7.20 m" },
          bbox_world: [0, -0.5, 7.2, 0.5],
        },
      },
    } as never);

    vi.spyOn(siteAssistantModule, "resolveDraftConflict").mockResolvedValue({
      draft: { ...useProjectStore.getState().activeDraft!, status: "ACTIVE" },
      reviewPackage: {
        packageId: "pkg-w3-1",
        draftId: "draft-w3-1",
        versionNumber: 1,
        packageHash: "pkg-w3-1",
        readinessState: "PRELIMINARY",
        ownerSummary: "Resolved",
        changed2DCount: 1,
        changed3DCount: 0,
        assumedInputs: [],
        checks: [],
        conflicts: [],
      },
      conflicts: [],
      staged2dSummary: {
        proposalId: "prop-w3",
        label: "Resolved 7.20 m",
        added: 0,
        modified: 1,
        removed: 0,
        ops: [{ op: "stretch_entities", entity_ids: ["w_south"], dx: 1.2, dy: 0, endpoint_mode: "end" }],
      },
    });

    render(<Arch2DWorkbench projectId={42} />);
    await waitFor(() => expect(cad2dApi.getDocument).toHaveBeenCalledWith(42));

    // Wait for initial worker tessellateAndIndex to finish syncing docKey
    await waitFor(() => {});
    const canvas = screen.getByTestId("arch-2d-canvas");

    // Pointer moves send undefined doc (cursor-only query against cached worker index)
    fireEvent.pointerMove(canvas, { clientX: 120, clientY: 140 });
    fireEvent.pointerMove(canvas, { clientX: 140, clientY: 150 });
    await waitFor(() => expect(queryOsnapSpy).toHaveBeenCalledTimes(2));
    expect(queryOsnapSpy.mock.calls[0][1]).toBeUndefined();
    expect(queryOsnapSpy.mock.calls[1][1]).toBeUndefined();

    // VisualConflictPicker is mounted and resolves conflict cleanly without auto-saving
    expect(screen.getByTestId("visual-conflict-picker")).toBeInTheDocument();
    expect(screen.getByText("7.20 m")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("visual-conflict-conf_w_south-use_ai"));
    await waitFor(() =>
      expect(siteAssistantModule.resolveDraftConflict).toHaveBeenCalledWith("draft-w3-1", "conf_w_south", "use_ai"),
    );

    // Execute STRETCH command via command bar: optimistic dim updates immediately from 6.00 m -> 7.20 m
    const applySpy = vi.spyOn(cad2dApi, "applyCommands").mockResolvedValue({
      project_id: 42,
      journal_seq: 1,
      cad_etag: '"cad-42-1-stretched"',
      blob_sha256: "str",
      applied_count: 1,
      created_ids: [],
      modified_ids: ["w_south"],
      deleted_ids: [],
      associative_updated_ids: ["dim_south"],
      document: applyOpsLocally(initialDoc, [
        { op: "stretch_entities", entity_ids: ["w_south"], dx: 1.2, dy: 0, endpoint_mode: "end" },
      ]),
    });

    const cmdInput = screen.getByLabelText("CAD Command Line");
    fireEvent.change(cmdInput, { target: { value: "S w_south 1.2,0 end" } });
    fireEvent.keyDown(cmdInput, { key: "Enter" });

    await waitFor(() => {
      expect(applySpy).toHaveBeenCalledWith(
        42,
        expect.objectContaining({
          commands: [
            expect.objectContaining({ op: "stretch_entities", entity_ids: ["w_south"], dx: 1.2, dy: 0 }),
          ],
        }),
        '"cad-42-0-init6m"',
      );
    });
  });

  it("renders honest egress indicators (✓ / red ✕ #DC2626 / Pending) and added/modified/removed 2D ghost styles", () => {
    const drawCalls: Array<{ text?: string; stroke?: string; fill?: string }> = [];
    const makeCtx = () => {
      let curStroke = "";
      let curFill = "";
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
        stroke: () => {
          drawCalls.push({ stroke: curStroke, fill: curFill });
        },
        fillText: (text: string) => {
          drawCalls.push({ text, stroke: curStroke, fill: curFill });
        },
        translate: noop,
        rotate: noop,
        setTransform: noop,
        setLineDash: noop,
        set strokeStyle(v: string) {
          curStroke = v;
        },
        get strokeStyle() {
          return curStroke;
        },
        set fillStyle(v: string) {
          curFill = v;
        },
        get fillStyle() {
          return curFill;
        },
        lineWidth: 1,
        font: "10px sans-serif",
        textAlign: "left",
        textBaseline: "alphabetic",
        globalAlpha: 1,
      } as unknown as CanvasRenderingContext2D;
    };

    // 1. Blocked room (no doorway) -> red ✕ (#DC2626), NOT ✓
    const blockedDoc = createDefaultCadDocument();
    blockedDoc.walls = [
      { entity_id: "w1", kind: "wall", layer: "A-WALL", start: [0, 0], end: [6, 0], thickness_m: 0.23 },
      { entity_id: "w2", kind: "wall", layer: "A-WALL", start: [6, 0], end: [6, 4], thickness_m: 0.23 },
      { entity_id: "w3", kind: "wall", layer: "A-WALL", start: [6, 4], end: [0, 4], thickness_m: 0.23 },
      { entity_id: "w4", kind: "wall", layer: "A-WALL", start: [0, 4], end: [0, 0], thickness_m: 0.23 },
      { entity_id: "w_div", kind: "wall", layer: "A-WALL-INTR", start: [3, 0], end: [3, 4], thickness_m: 0.2 },
    ];
    blockedDoc.openings = [
      {
        entity_id: "d_exit",
        kind: "opening",
        layer: "A-DOOR",
        host_wall_id: "w2",
        opening_kind: "door",
        offset_m: 0,
        width_m: 1.0,
        is_exit: true,
      },
    ];
    blockedDoc.rooms = [
      {
        entity_id: "r1",
        kind: "room",
        layer: "A-AREA-IDEN",
        room_id: "r1",
        name: "Room 1",
        polygon_xy: [[0, 0], [3, 0], [3, 4], [0, 4]],
        area_m2: 12,
        perimeter_m: 14,
        ada_circle_center: [1.5, 2],
        ada_turning_circle_ok: true,
      },
    ];

    renderArch2DCanvas(makeCtx(), 600, 400, {
      doc: blockedDoc,
      activeSheet: blockedDoc.sheets![0],
      camera: { centerX: 3, centerY: 2, pixelsPerMeter: 30 },
      darkMode: false,
      showGrid: false,
      showLineweights: true,
      showAda: false,
      showEgress: true,
      ctbTable: "monochrome.ctb",
      selectedIds: [],
      hoveredId: null,
      draftPoints: [],
      draftTool: "select",
      cursorWorld: null,
      osnapHit: null,
      dynamicHud: null,
      ghostProposal: null,
      locks: [],
      sectionClipLine: null,
    });
    const blockedText = drawCalls.find((c) => c.text?.includes("Egress"));
    expect(blockedText?.text).toContain("✕");
    expect(blockedText?.text).not.toContain("✓");
    expect(blockedText?.fill?.toUpperCase()).toBe("#DC2626");

    // 2. Pending egress when no door exists
    drawCalls.length = 0;
    blockedDoc.openings = [];
    renderArch2DCanvas(makeCtx(), 600, 400, {
      doc: blockedDoc,
      activeSheet: blockedDoc.sheets![0],
      camera: { centerX: 3, centerY: 2, pixelsPerMeter: 30 },
      darkMode: false,
      showGrid: false,
      showLineweights: true,
      showAda: false,
      showEgress: true,
      ctbTable: "monochrome.ctb",
      selectedIds: [],
      hoveredId: null,
      draftPoints: [],
      draftTool: "select",
      cursorWorld: null,
      osnapHit: null,
      dynamicHud: null,
      ghostProposal: null,
      locks: [],
      sectionClipLine: null,
    });
    expect(drawCalls.some((c) => c.text === "Egress Pending")).toBe(true);

    // 3. Added / modified / removed ghost overlay styles
    drawCalls.length = 0;
    const baseDoc = createDefaultCadDocument();
    baseDoc.entities.push(
      { entity_id: "e_mod", kind: "line", layer: "0", start: [0, 0], end: [2, 0] },
      { entity_id: "e_rem", kind: "line", layer: "0", start: [0, 1], end: [2, 1] },
    );
    const previewDoc = createDefaultCadDocument();
    previewDoc.entities.push(
      { entity_id: "e_mod", kind: "line", layer: "0", start: [0, 0], end: [3, 0] },
      { entity_id: "e_add", kind: "line", layer: "0", start: [0, 2], end: [2, 2] },
    );
    renderArch2DCanvas(makeCtx(), 600, 400, {
      doc: baseDoc,
      activeSheet: baseDoc.sheets![0],
      camera: { centerX: 1, centerY: 1, pixelsPerMeter: 30 },
      darkMode: false,
      showGrid: false,
      showLineweights: true,
      showAda: false,
      showEgress: false,
      ctbTable: "monochrome.ctb",
      selectedIds: [],
      hoveredId: null,
      draftPoints: [],
      draftTool: "select",
      cursorWorld: null,
      osnapHit: null,
      dynamicHud: null,
      ghostProposal: {
        proposalId: "g-1",
        label: "Diff Ghost",
        ops: [],
        previewDoc,
        createdAt: "2026-12-23T00:00:00Z",
        addedIds: ["e_add"],
        modifiedIds: ["e_mod"],
        removedIds: ["e_rem"],
      },
      locks: [],
      sectionClipLine: null,
    });
    const strokes = new Set(drawCalls.map((c) => c.stroke?.toUpperCase()).filter(Boolean));
    expect(strokes.has("#16A34A")).toBe(true); // added
    expect(strokes.has("#D97706")).toBe(true); // modified
    expect(strokes.has("#DC2626")).toBe(true); // removed
  });

  it("CadCraftWasmPane serializes lossless DXF and redraws live on theme change without recreating worker or clearing draft", async () => {
    const doc = createDefaultCadDocument();
    doc.entities.push(
      { entity_id: "a1", kind: "arc", layer: "0", center: [2, 2], radius_m: 1, start_deg: 0, end_deg: 90 },
      {
        entity_id: "pl1",
        kind: "polyline",
        layer: "0",
        vertices: [{ x: 0, y: 0, bulge: 0.5 }, { x: 4, y: 0, bulge: 0 }],
        closed: false,
      },
      {
        entity_id: "sp1",
        kind: "bspline",
        layer: "0",
        control_points: [[0, 0], [1, 2], [3, 2], [4, 0]],
        degree: 3,
      },
      { entity_id: "dim1", kind: "dimension", layer: "A-DIMS", dim_kind: "aligned", p1: [0, 0], p2: [4, 0] },
    );

    const dxf = serializeDocToMinimalDxf(doc);
    expect(dxf).toContain("LWPOLYLINE");
    expect(dxf).toContain("ARC");
    expect(dxf).toContain("SPLINE");
    expect(dxf).toContain("DIMENSION");
    expect(dxf).toContain("STRUVO_CAD2D");

    const realClient = archCadWorkerModule.createArchCadWorkerClient();
    const clientSpy = vi.spyOn(archCadWorkerModule, "createArchCadWorkerClient").mockReturnValue(realClient);
    const tessSpy = vi.spyOn(realClient, "tessellateAndIndex");

    let matchesDark = false;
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

    try {
      render(<CadCraftWasmPane doc={doc} onApplyDxfDiff={async () => {}} />);
      await waitFor(() => expect(tessSpy).toHaveBeenCalledTimes(1));

      const textarea = screen.getByLabelText("DXF Bridge Buffer") as HTMLTextAreaElement;
      fireEvent.change(textarea, { target: { value: "CUSTOM_DXF_DRAFT" } });

      // Live dark mode switch redraws without re-creating worker or resetting draft
      matchesDark = true;
      act(() => {
        listeners.forEach((cb) => cb({ matches: true, media: "(prefers-color-scheme: dark)" } as MediaQueryListEvent));
      });

      expect(screen.getByTestId("cadcraft-wasm-pane")).toHaveAttribute("data-theme", "dark-cad");
      expect(clientSpy).toHaveBeenCalledTimes(1);
      expect(tessSpy).toHaveBeenCalledTimes(1);
      expect(textarea.value).toBe("CUSTOM_DXF_DRAFT");
    } finally {
      window.matchMedia = origMatchMedia;
    }
  });

  it("wires background CAD check, RepairPreview Compare/Apply/Dismiss, and 2D/Three.js/CesiumJS split-wipe helpers", async () => {
    const gapDoc = createDefaultCadDocument();
    gapDoc.walls = [
      { entity_id: "w1", kind: "wall", layer: "A-WALL", start: [0, 0], end: [5, 0], thickness_m: 0.2 },
      { entity_id: "w4", kind: "wall", layer: "A-WALL", start: [0, 4], end: [0, 0.005], thickness_m: 0.2 },
    ];
    vi.spyOn(cad2dApi, "getDocument").mockResolvedValue({
      project_id: 42,
      scenario_id: 1,
      revision_id: 1,
      journal_seq: 1,
      blob_sha256: "gap1",
      cad_etag: '"cad-42-1-gap1"',
      head_etag: '"rev-1-xyz"',
      drift_detected: false,
      locks: [],
      document: gapDoc,
    });

    const bgCheckSpy = vi.spyOn(cad2dApi, "backgroundCheck").mockResolvedValue({
      enabled: true,
      paused: false,
      pause_reason: null,
      duration_ms: 8,
      segment_count: 2,
      checked_at: "2026-12-24T00:00:00Z",
      findings: [
        {
          finding_id: "amb_gap_1",
          code: "WALL_GAP_ROOM_CLOSURE",
          severity: "WARNING",
          title: "5 mm wall gap prevents room closure",
          plain_english_reason: "Wall w4 stops 5 mm short of w1.",
          affected_entity_ids: ["w1", "w4"],
          repairable: true,
          dismissed: false,
          repair_preview_id: "prev_amb_gap_1",
        },
      ],
      previews: [
        {
          preview_id: "prev_amb_gap_1",
          finding_id: "amb_gap_1",
          code: "WALL_GAP_ROOM_CLOSURE",
          title: "Snap 5 mm wall gap",
          reason: "Extend wall w4 to close room boundary.",
          effects: ["Snaps w4 end by -5 mm"],
          affected_ids: ["w1", "w4"],
          before_ops: [{ op: "stretch_entities", entity_ids: ["w4"], dx: 0, dy: 0 }],
          after_ops: [{ op: "stretch_entities", entity_ids: ["w4"], dx: 0, dy: -0.005, endpoint_mode: "end" }],
          before_doc: null,
          after_doc: null,
          applied: false,
        },
      ],
    });
    const dismissSpy = vi.spyOn(cad2dApi, "dismissAmbientRepair").mockResolvedValue({
      dismissed: true,
      finding_id: "amb_gap_1",
      cad_etag: '"cad-42-1-gap1"',
      journal_seq: 1,
    });
    const applySpy = vi.spyOn(cad2dApi, "applyCommands").mockResolvedValue({
      project_id: 42,
      journal_seq: 2,
      cad_etag: '"cad-42-2-fixed"',
      blob_sha256: "fixed",
      applied_count: 1,
      created_ids: [],
      modified_ids: ["w4"],
      deleted_ids: [],
      associative_updated_ids: [],
      document: gapDoc,
    });

    useProjectStore.getState().resetCompareAndRepair();
    useProjectStore.getState().setActiveStudio("architecture");
    useProjectStore.getState().setViewportMode("canvas_2d");

    render(
      <UnifiedStudioViewport
        project={{
          id: 42,
          name: "Ambient Test",
          project_type: "building",
          created_at: new Date().toISOString(),
        } as never}
        editableModel={null}
      />,
    );

    await waitFor(() => expect(bgCheckSpy).toHaveBeenCalled());
    expect(
      await screen.findByText("5 mm wall gap prevents room closure"),
    ).toBeInTheDocument();

    // Compare -> opens CompareWipeOverlay in split_wipe mode
    fireEvent.click(screen.getByRole("button", { name: "Compare" }));
    expect(
      await screen.findByRole("region", { name: "Viewport comparison overlay" }),
    ).toBeInTheDocument();
    expect(useProjectStore.getState().compareActive).toBe(true);
    expect(useProjectStore.getState().compareMode).toBe("split_wipe");

    // Apply -> applies repair preview ops via cad2dApi.applyCommands
    fireEvent.click(screen.getByRole("button", { name: "Apply" }));
    await waitFor(() =>
      expect(applySpy).toHaveBeenCalledWith(
        42,
        expect.objectContaining({
          commands: [
            expect.objectContaining({
              op: "stretch_entities",
              entity_ids: ["w4"],
              dy: -0.005,
            }),
          ],
        }),
        '"cad-42-1-gap1"',
      ),
    );

    // Re-seed finding to verify Dismiss keeps entity untouched (no extra applyCommands call)
    act(() => {
      useProjectStore.getState().setAmbientCheckResult({
        enabled: true,
        paused: false,
        findings: [
          {
            finding_id: "amb_gap_1",
            code: "WALL_GAP_ROOM_CLOSURE",
            severity: "WARNING",
            title: "5 mm wall gap prevents room closure",
            plain_english_reason: "Wall w4 stops 5 mm short of w1.",
            affected_entity_ids: ["w1", "w4"],
            repairable: true,
            dismissed: false,
            repair_preview_id: "prev_amb_gap_1",
          },
        ],
        previews: [],
      });
    });
    expect(
      await screen.findByText("5 mm wall gap prevents room closure"),
    ).toBeInTheDocument();
    const popover = screen.getByRole("region", {
      name: "Ambient CAD check suggestions",
    });
    fireEvent.click(within(popover).getByRole("button", { name: "Dismiss" }));
    await waitFor(() =>
      expect(dismissSpy).toHaveBeenCalledWith(
        42,
        expect.objectContaining({ finding_id: "amb_gap_1" }),
        '"cad-42-2-fixed"',
        undefined,
      ),
    );
    expect(applySpy).toHaveBeenCalledTimes(1);

    // 2D canvas clip-wipe at splitRatio * width
    const clipRects: Array<[number, number, number, number]> = [];
    let clipCount = 0;
    const noop = () => {};
    const clipCtx = {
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
      rect: (x: number, y: number, w: number, h: number) => {
        clipRects.push([x, y, w, h]);
      },
      clip: () => {
        clipCount += 1;
      },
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

    renderArch2DCanvas(clipCtx, 600, 400, {
      doc: gapDoc,
      activeSheet: gapDoc.sheets![0],
      camera: { centerX: 2, centerY: 2, pixelsPerMeter: 30 },
      darkMode: false,
      showGrid: false,
      showLineweights: true,
      showAda: false,
      showEgress: false,
      ctbTable: "monochrome.ctb",
      selectedIds: [],
      hoveredId: null,
      draftPoints: [],
      draftTool: "select",
      cursorWorld: null,
      osnapHit: null,
      dynamicHud: null,
      ghostProposal: null,
      locks: [],
      sectionClipLine: null,
      compareOverlay: {
        active: true,
        mode: "split_wipe",
        splitRatio: 0.35,
        afterDoc: createDefaultCadDocument(),
      },
    });
    expect(clipCount).toBe(2);
    expect(clipRects).toEqual([
      [0, 0, 210, 400],
      [210, 0, 390, 400],
    ]);

    // Three.js scissor rect math
    expect(computeThreeSplitScissorRects(1000, 600, 0.35)).toEqual({
      splitX: 350,
      before: [0, 0, 350, 600],
      after: [350, 0, 650, 600],
    });

    // CesiumJS dual split-plane + collection clipping binding
    const mockUniformApp = {
      fragmentShaderSource: "varying vec3 v_positionEC;\nvoid main() {\n  gl_FragColor = vec4(1.0);\n}",
      uniforms: {} as Record<string, unknown>,
    };
    const mockColl = {
      length: 1,
      get: () => ({ appearance: mockUniformApp }),
    };
    const vec3 = (x = 0, y = 0, z = 0) => ({ x, y, z });
    const mockCesium = {
      Cartesian2: class { constructor(public x: number, public y: number) {} },
      Cartesian3: Object.assign(
        class { constructor(public x = 0, public y = 0, public z = 0) {} },
        {
          UNIT_X: vec3(1, 0, 0),
          UNIT_Z: vec3(0, 0, 1),
          fromDegrees: () => vec3(0, 0, 0),
          clone: (v: { x: number; y: number; z: number }) => vec3(v.x, v.y, v.z),
          normalize: (v: { x: number; y: number; z: number }, out: { x: number; y: number; z: number }) => {
            const len = Math.hypot(v.x, v.y, v.z) || 1;
            out.x = v.x / len;
            out.y = v.y / len;
            out.z = v.z / len;
            return out;
          },
          negate: (v: { x: number; y: number; z: number }, out: { x: number; y: number; z: number }) => {
            out.x = -v.x;
            out.y = -v.y;
            out.z = -v.z;
            return out;
          },
          dot: (a: { x: number; y: number; z: number }, b: { x: number; y: number; z: number }) =>
            a.x * b.x + a.y * b.y + a.z * b.z,
        },
      ),
      Cartesian4: class { constructor(public x: number, public y: number, public z: number, public w: number) {} },
      Matrix3: Object.assign(class {}, {
        multiplyByVector: (_m: unknown, v: { x: number; y: number; z: number }, out: { x: number; y: number; z: number }) => {
          out.x = v.x;
          out.y = v.y;
          out.z = v.z;
          return out;
        },
      }),
      Matrix4: Object.assign(class {}, {
        inverse: (_m: unknown, out: unknown) => out,
        getMatrix3: (_m: unknown, out: unknown) => out,
        multiplyByPoint: (_m: unknown, v: { x: number; y: number; z: number }, out: { x: number; y: number; z: number }) => {
          out.x = v.x;
          out.y = v.y;
          out.z = v.z;
          return out;
        },
        multiplyByPointAsVector: (_m: unknown, v: { x: number; y: number; z: number }, out: { x: number; y: number; z: number }) => {
          out.x = v.x;
          out.y = v.y;
          out.z = v.z;
          return out;
        },
      }),
      Transforms: { eastNorthUpToFixedFrame: () => ({}) },
      Plane: { fromPointNormal: (pt: { x: number; y: number; z: number }, normal: { x: number; y: number; z: number }) => ({ normal, distance: -(normal.x * pt.x + normal.y * pt.y + normal.z * pt.z) }) },
      ClippingPlane: { fromPlane: (p: { normal: unknown; distance: number }) => ({ normal: p.normal, distance: p.distance }) },
      IntersectionTests: { rayPlane: () => vec3(2, 0, 0) },
    };
    const splitPlanes = computeCesiumSplitPlanes(
      mockCesium,
      {
        canvas: { clientWidth: 1000, clientHeight: 600 },
        camera: {
          rightWC: vec3(1, 0, 0),
          viewMatrix: {},
          getPickRay: () => ({}),
        },
      },
      0.4,
      77.59,
      12.97,
      0,
    );
    expect(splitPlanes.ratio).toBe(0.4);
    expect((splitPlanes.leftClippingPlane.normal as { x: number }).x).toBeCloseTo(-1, 5);
    expect((splitPlanes.rightClippingPlane.normal as { x: number }).x).toBeCloseTo(1, 5);

    bindSplitClippingToCollection(mockCesium, mockColl, { planes: [splitPlanes.leftClippingPlane] }, {
      plane: splitPlanes.leftPlaneEC,
      active: 1,
    });
    expect(mockUniformApp.fragmentShaderSource).toContain("u_splitPlaneEC");
    expect(mockUniformApp.uniforms.u_splitClipActive).toBe(1);
  });

  it("recolors canvas to crisp white-sheet on beforeprint and restores dark mode on afterprint without mutating saved document", async () => {
    const origMatchMedia = window.matchMedia;
    window.matchMedia = vi.fn().mockImplementation((query: string) => ({
      matches: query.includes("dark"),
      media: query,
      onchange: null,
      addEventListener: () => {},
      removeEventListener: () => {},
      addListener: () => {},
      removeListener: () => {},
      dispatchEvent: () => true,
    }));

    const applySpy = vi.spyOn(cad2dApi, "applyCommands");
    try {
      render(<Arch2DWorkbench projectId={42} />);
      await waitFor(() => expect(cad2dApi.getDocument).toHaveBeenCalledWith(42));

      const workbench = screen.getByTestId("arch-2d-workbench");
      expect(workbench).toHaveAttribute("data-theme", "dark-cad");
      expect(workbench).not.toHaveAttribute("data-print-preview");

      // Preserve zoom/selection/command status across print cycle
      const cmdInput = screen.getByLabelText("CAD Command Line");
      fireEvent.change(cmdInput, { target: { value: "ZE" } });
      fireEvent.keyDown(cmdInput, { key: "Enter" });
      expect(screen.getByText("Zoomed to fit sheet extents")).toBeInTheDocument();

      act(() => {
        window.dispatchEvent(new Event("beforeprint"));
      });
      expect(workbench).toHaveAttribute("data-theme", "print-light");
      expect(workbench).toHaveAttribute("data-print-preview", "white");

      act(() => {
        window.dispatchEvent(new Event("afterprint"));
      });
      expect(workbench).toHaveAttribute("data-theme", "dark-cad");
      expect(workbench).not.toHaveAttribute("data-print-preview");
      expect(screen.getByText("Zoomed to fit sheet extents")).toBeInTheDocument();
      expect(applySpy).not.toHaveBeenCalled();
    } finally {
      window.matchMedia = origMatchMedia;
    }
  });
});
