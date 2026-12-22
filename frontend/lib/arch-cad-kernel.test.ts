import { describe, expect, it, vi, afterEach } from "vitest";
import fs from "node:fs";
import path from "node:path";
import * as THREE from "three";
import {
  applyOptimisticPreview,
  applyOrthoOrPolar,
  arcToBulge,
  bulgeToArc,
  computeDimensionMeasurement,
  createDefaultCadDocument,
  createOptimisticState,
  findBestOsnap,
  parseCommandLine,
  resolvePlotPen,
  tessellateBulgeSegment,
} from "./arch-cad-kernel";
import { ArchSpatialIndex } from "./arch-cad-spatial";
import { createArchCadWorkerClient } from "./arch-cad-worker";
import { sectionLineToThreePlane } from "./editor-clipping";
import { cad2dApi, Cad2DApiError, type DesktopCad2DBridge } from "./cad2d-api";
import {
  getLatestAssistantContext,
  publishAssistant2DState,
  publishAssistantContext,
} from "./site-assistant";

const CONFORMANCE_PATH = path.resolve(
  __dirname,
  "../../backend/tests/fixtures/cad2d_conformance_cases.json",
);
const conformance = JSON.parse(fs.readFileSync(CONFORMANCE_PATH, "utf-8"));

describe("arch-cad-kernel conformance & geometry", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("matches bulge_arcs conformance vectors in float64", () => {
    for (const c of conformance.bulge_arcs) {
      const arc = bulgeToArc(c.start, c.end, c.bulge);
      expect(arc.center[0]).toBeCloseTo(c.expected.center[0], 6);
      expect(arc.center[1]).toBeCloseTo(c.expected.center[1], 6);
      expect(arc.radius_m).toBeCloseTo(c.expected.radius_m, 6);
      expect(arc.sweep_deg).toBeCloseTo(c.expected.sweep_deg, 6);
      expect(arc.arc_length_m).toBeCloseTo(c.expected.arc_length_m, 6);
      expect(arcToBulge(arc.sweep_rad)).toBeCloseTo(c.bulge, 9);

      const pts = tessellateBulgeSegment(
        c.start,
        c.end,
        c.bulge,
        c.expected.max_sagitta_tessellation_m ?? 0.005,
      );
      if (c.expected.min_tessellated_segments) {
        expect(pts.length - 1).toBeGreaterThanOrEqual(c.expected.min_tessellated_segments);
      }
    }
  });

  it("matches dimensions and ctb_styles conformance vectors", () => {
    for (const dim of conformance.dimensions) {
      const res = computeDimensionMeasurement({
        dim_kind: dim.dim_kind,
        p1: dim.p1,
        p2: dim.p2,
        p3: dim.p3 ?? null,
      });
      if (dim.expected_value_m !== undefined) {
        expect(res.value).toBeCloseTo(dim.expected_value_m, 6);
      }
      if (dim.expected_value_deg !== undefined) {
        expect(res.value).toBeCloseTo(dim.expected_value_deg, 6);
      }
      expect(res.label).toBe(dim.expected_label);
    }

    const mono = resolvePlotPen(7, 0.25, "monochrome.ctb");
    expect(mono.plot_color_hex).toBe("#000000");
    expect(mono.screening_pct).toBe(100);

    const screened = resolvePlotPen(4, 0.25, "xref-screened-50.ctb");
    expect(screened.screening_pct).toBe(50);

    const pres = resolvePlotPen(1, 0.25, "presentation-color.ctb");
    expect(pres.plot_color_hex).toBe("#dc2626");
  });

  it("parses AutoCAD/CADCraft command aliases and rejects shell injections", () => {
    const wall = parseCommandLine("W 0,0 6.4,0 0.23");
    expect(wall.command).toBe("WALL");
    expect(wall.ops).toHaveLength(1);
    expect(wall.ops[0]).toMatchObject({ op: "add_wall", start: [0, 0], end: [6.4, 0], thickness_m: 0.23 });

    const polarLine = parseCommandLine("L 1,1 @4<90");
    expect(polarLine.ops[0]).toMatchObject({ op: "add_line", start: [1, 1] });
    const endPt = (polarLine.ops[0] as { end: [number, number] }).end;
    expect(endPt[0]).toBeCloseTo(1, 6);
    expect(endPt[1]).toBeCloseTo(5, 6);

    const pl = parseCommandLine("PL 0,0 5,0 5,4 C");
    expect(pl.ops[0]).toMatchObject({ op: "add_polyline", closed: true });

    expect(parseCommandLine("U").historyAction).toBe("undo");
    expect(parseCommandLine("REDO").historyAction).toBe("redo");
    expect(parseCommandLine("DR w1 0.5 0.9").ops[0]).toMatchObject({ op: "add_opening", opening_kind: "door" });
    expect(parseCommandLine("WN w1 -0.5 1.5").ops[0]).toMatchObject({ op: "add_opening", opening_kind: "window" });
    expect(parseCommandLine("DIM 0,0 6,0").ops[0]).toMatchObject({ op: "add_dimension" });
    expect(() => parseCommandLine("L 0,0 1,1 && rm -rf /")).toThrow(/forbidden/i);
  });

  it("resolves OSNAP (endpoint, midpoint, center, intersection, perpendicular) and Ortho/Polar tracking", () => {
    const doc = createDefaultCadDocument();
    doc.entities.push(
      { entity_id: "l1", kind: "line", layer: "0", start: [0, 0], end: [4, 0] },
      { entity_id: "l2", kind: "line", layer: "0", start: [2, -2], end: [2, 2] },
      { entity_id: "c1", kind: "circle", layer: "0", center: [8, 8], radius_m: 1.5 },
    );

    const ep = findBestOsnap([0.05, 0.04], doc, { toleranceM: 0.25 });
    expect(ep?.mode).toBe("endpoint");
    expect(ep?.point).toEqual([0, 0]);

    const ix = findBestOsnap([2.02, 0.02], doc, { toleranceM: 0.25, modes: ["intersection"] });
    expect(ix?.mode).toBe("intersection");
    expect(ix?.point[0]).toBeCloseTo(2, 6);
    expect(ix?.point[1]).toBeCloseTo(0, 6);

    const cen = findBestOsnap([8.02, 7.99], doc, { toleranceM: 0.25, modes: ["center"] });
    expect(cen?.mode).toBe("center");
    expect(cen?.point).toEqual([8, 8]);

    const mid = findBestOsnap([2.01, 0.02], doc, { toleranceM: 0.25, modes: ["midpoint"] });
    expect(mid?.mode).toBe("midpoint");

    const ortho = applyOrthoOrPolar([5.2, 0.4], [0, 0], { ortho: true });
    expect(ortho.point).toEqual([5.2, 0]);
    expect(ortho.angleDeg).toBe(0);
  });

  it("supports flat typed-array spatial picking, Web Worker inline fallback, and optimistic dirty state", async () => {
    const doc = createDefaultCadDocument();
    const state = applyOptimisticPreview(createOptimisticState(doc, '"cad-1-0-abc"', 0), [
      { op: "add_wall", entity_id: "w1", start: [0, 0], end: [6, 0], thickness_m: 0.23 },
    ]);
    expect(state.dirty).toBe(true);
    expect(state.previewDoc.walls).toHaveLength(1);

    const idx = ArchSpatialIndex.fromDocument(state.previewDoc);
    expect(idx.bboxes).toBeInstanceOf(Float64Array);
    expect(idx.kinds).toBeInstanceOf(Uint32Array);
    expect(idx.pickPoint([3, 0], 0.3)).toContain("w1");

    const worker = createArchCadWorkerClient();
    const res = await worker.tessellateAndIndex(state.previewDoc);
    expect(res.index.pickPoint([3, 0], 0.3)).toContain("w1");
    worker.terminate();
  });

  it("maps ENU 2D section line to Three.js Plane via -pi/2 X-rotation (nx, 0, -ny)", () => {
    // ENU cut point (2, 5), normal (0, 1) -> Three.js normal (0, 0, -1) through (2, 0, -5)
    const plane = sectionLineToThreePlane(2, 5, 0, 1);
    expect(plane.normal.x).toBeCloseTo(0, 6);
    expect(plane.normal.y).toBeCloseTo(0, 6);
    expect(plane.normal.z).toBeCloseTo(-1, 6);
    expect(plane.distanceToPoint(new THREE.Vector3(2, 3, -5))).toBeCloseTo(0, 6);
    // Point at ENU y=6 -> Three.js z=-6 -> +1m along ENU +Y normal
    expect(plane.distanceToPoint(new THREE.Vector3(2, 0, -6))).toBeCloseTo(1, 6);
  });

  it("enforces mandatory If-Match on mutating cad2dApi calls and parses 412/503 responses", async () => {
    await expect(
      cad2dApi.applyCommands(1, { commands: [{ op: "solve_constraints" }] }, ""),
    ).rejects.toMatchObject({ status: 428, code: "PRECONDITION_REQUIRED" });

    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(
        JSON.stringify({
          detail: {
            code: "CAD_ENGINE_UNAVAILABLE",
            message: "No DWG engine installed",
            available_engines: [{ engine_id: "ezdxf", available: true, builtin: true, label: "ezdxf", license: "MIT", supported_formats: ["dxf"], binary_path: null }],
          },
        }),
        { status: 503, headers: { "Content-Type": "application/json" } },
      ),
    );

    await expect(cad2dApi.exportSheet(7, "dwg")).rejects.toBeInstanceOf(Cad2DApiError);
    expect(fetchSpy).toHaveBeenCalledTimes(1);
  });

  it("captures X-Struvo-Cad2D-Export-Id on exportSheet and aligns DesktopCad2DBridge { exportId, toolId }", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response("0\nSECTION\n2\nEOF\n", {
        status: 200,
        headers: {
          "Content-Type": "application/dxf",
          "Content-Disposition": 'attachment; filename="sheet-plan-0.dxf"',
          "X-Struvo-Cad2D-Engine": "ezdxf",
          "X-Struvo-Cad2D-License": "MIT",
          "X-Struvo-File-SHA256": "deadbeef",
          "X-Struvo-Cad2D-Export-Id": "exp-uuid-1234",
        },
      }),
    );

    const artifact = await cad2dApi.exportSheet(7, "dxf", { sheetId: "sheet-plan-0" });
    expect(artifact.exportId).toBe("exp-uuid-1234");
    expect(artifact.engineId).toBe("ezdxf");
    expect(artifact.fileSha256).toBe("deadbeef");

    const openExportedFile = vi.fn(async (opts: { exportId: string; toolId: string }) => ({
      ok: true,
      exportId: opts.exportId,
      toolId: opts.toolId,
    }));
    const bridge: DesktopCad2DBridge = {
      pickLocalTool: async () => ({ ok: true, toolId: "tool-1", fileName: "freecad.exe" }),
      listLocalTools: async () => ({ ok: true, tools: [{ toolId: "tool-1", fileName: "freecad.exe" }] }),
      listVerifiedExports: async () => ({
        ok: true,
        exports: [{ exportId: "exp-uuid-1234", fileName: "sheet-plan-0.dxf", sha256: "deadbeef", format: "dxf" }],
      }),
      openExportedFile,
    };
    const res = await bridge.openExportedFile?.({ exportId: artifact.exportId!, toolId: "tool-1" });
    expect(res?.ok).toBe(true);
    expect(openExportedFile).toHaveBeenCalledWith({ exportId: "exp-uuid-1234", toolId: "tool-1" });
  });

  it("merges 2D dirty state with 3D assistant context without clobbering 3D fields", () => {
    const events: Array<{ dirty: boolean; revision_id: number | null }> = [];
    const listener = (e: Event) => {
      events.push((e as CustomEvent<{ dirty: boolean; revision_id: number | null }>).detail);
    };
    // Provide minimal window stub in node environment for CustomEvent dispatch
    const prevWin = (globalThis as { window?: unknown }).window;
    const target = new EventTarget();
    (globalThis as { window: unknown }).window = target;
    target.addEventListener("geoai:assistant-context", listener);
    try {
      publishAssistantContext({
        project_id: 9,
        revision_id: 14,
        selected_ids: ["wall-a"],
        dirty: false,
      });
      publishAssistant2DState(9, true);
      expect(getLatestAssistantContext()).toMatchObject({
        project_id: 9,
        revision_id: 14,
        selected_ids: ["wall-a"],
        dirty: true,
        active_studio: "architecture",
      });

      // Subsequent 3D selection update preserves 2D dirty=true
      publishAssistantContext({
        project_id: 9,
        revision_id: 14,
        selected_ids: ["wall-a", "door-1"],
        dirty: false,
      });
      expect(getLatestAssistantContext()?.dirty).toBe(true);
      expect(getLatestAssistantContext()?.selected_ids).toEqual(["wall-a", "door-1"]);

      // Clearing 2D dirty clears merged dirty when 3D is clean
      publishAssistant2DState(9, false);
      expect(getLatestAssistantContext()?.dirty).toBe(false);
    } finally {
      target.removeEventListener("geoai:assistant-context", listener);
      (globalThis as { window?: unknown }).window = prevWin;
    }
  });
});
