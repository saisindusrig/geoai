import { describe, expect, it, vi, afterEach } from "vitest";
import fs from "node:fs";
import path from "node:path";
import * as THREE from "three";
import {
  applyOpsLocally,
  applyOptimisticPreview,
  applyOrthoOrPolar,
  arcToBulge,
  bulgeToArc,
  compute2DCodeSummary,
  computeDimensionMeasurement,
  createDefaultCadDocument,
  createOptimisticState,
  findBestOsnap,
  intersectEntities,
  parseCommandLine,
  resolvePlotPen,
  tessellateBulgeSegment,
} from "./arch-cad-kernel";
import { ArchSpatialIndex } from "./arch-cad-spatial";
import { createArchCadWorkerClient } from "./arch-cad-worker";
import { clearWorkerSpatialCache } from "./arch-cad-worker-core";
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

  it("unifies OSNAP scoring (1.037 m fixture) and computes arc/circle/spline intersections", () => {
    const doc = createDefaultCadDocument();
    doc.entities.push(
      { entity_id: "l_h", kind: "line", layer: "0", start: [0, 0], end: [2.074, 0] },
      { entity_id: "l_v", kind: "line", layer: "0", start: [1.037, -1], end: [1.037, 1] },
      { entity_id: "c_a", kind: "circle", layer: "0", center: [10, 0], radius_m: 2 },
      { entity_id: "a_b", kind: "arc", layer: "0", center: [12, 0], radius_m: 2, start_deg: 90, end_deg: 270 },
      {
        entity_id: "sp_1",
        kind: "bspline",
        layer: "0",
        degree: 3,
        control_points: [
          [20, -1],
          [21, 2],
          [23, 2],
          [24, -1],
        ],
      },
      { entity_id: "l_sp", kind: "line", layer: "0", start: [20, 0.5], end: [24, 0.5] },
    );

    // 1.037 m intersection wins over midpoint (0.01 vs 0.02 weight) and nearest (0.08)
    const snap1037 = findBestOsnap([1.039, 0.004], doc, { toleranceM: 0.25 });
    expect(snap1037?.mode).toBe("intersection");
    expect(snap1037?.point[0]).toBeCloseTo(1.037, 6);
    expect(snap1037?.point[1]).toBeCloseTo(0.0, 6);

    // Endpoint at (0,0) beats closer nearest at (0.05, 0) because 0.05 + 0.0 < 0.002 + 0.08
    const epVsNear = findBestOsnap([0.05, 0.002], doc, { toleranceM: 0.25 });
    expect(epVsNear?.mode).toBe("endpoint");
    expect(epVsNear?.point).toEqual([0, 0]);

    // Circle vs Arc intersections at (11, ±sqrt(3))
    const caHits = intersectEntities(doc.entities[2], doc.entities[3]);
    expect(caHits).toHaveLength(2);
    expect(caHits[0][0]).toBeCloseTo(11, 5);
    expect(Math.abs(caHits[0][1])).toBeCloseTo(Math.sqrt(3), 5);

    // Spline vs Line intersections
    const spHits = intersectEntities(doc.entities[4], doc.entities[5]);
    expect(spHits.length).toBeGreaterThanOrEqual(2);
    const arcSnap = findBestOsnap([11.01, Math.sqrt(3) - 0.01], doc, {
      toleranceM: 0.25,
      modes: ["intersection"],
    });
    expect(arcSnap?.mode).toBe("intersection");
    expect(arcSnap?.point[0]).toBeCloseTo(11, 5);
  });

  it("removes the 400-segment intersection cap and hits <= 8 ms median / <= 16 ms p95 OSNAP latency up to 25,000 segments", async () => {
    const buildBenchmarkDoc = (segCount: number) => {
      const doc = createDefaultCadDocument();
      const cols = Math.ceil(Math.sqrt(segCount / 2));
      let id = 0;
      for (let r = 0; r < cols && id < segCount - 4; r++) {
        for (let c = 0; c < cols && id < segCount - 4; c++) {
          const x = c * 3.0;
          const y = r * 3.0;
          doc.entities.push({
            entity_id: `seg_${id++}`,
            kind: "line",
            layer: "0",
            start: [x, y],
            end: [x + 2.0, y],
          });
          doc.entities.push({
            entity_id: `seg_${id++}`,
            kind: "line",
            layer: "0",
            start: [x + 1.0, y - 1.0],
            end: [x + 1.0, y + 1.0],
          });
        }
      }
      // Include arc, circle, and bspline intersecting near (1000, 1000)
      doc.entities.push(
        { entity_id: "ix_line_a", kind: "line", layer: "0", start: [-5, 1.037], end: [5, 1.037] },
        { entity_id: "ix_line_b", kind: "line", layer: "0", start: [1.037, -5], end: [1.037, 5] },
        { entity_id: "ix_arc", kind: "arc", layer: "0", center: [500, 500], radius_m: 2, start_deg: 0, end_deg: 180 },
        { entity_id: "ix_cir", kind: "circle", layer: "0", center: [502, 500], radius_m: 2 },
        {
          entity_id: "ix_spl",
          kind: "bspline",
          layer: "0",
          degree: 3,
          control_points: [
            [700, 700],
            [701, 702],
            [703, 702],
            [704, 700],
          ],
        },
      );
      return doc;
    };

    const percentile = (arr: number[], p: number) => {
      const sorted = [...arr].sort((a, b) => a - b);
      const idx = Math.min(sorted.length - 1, Math.floor((p / 100) * sorted.length));
      return sorted[idx];
    };

    const sizes = [400, 401, 5000, 25000];
    const worker = createArchCadWorkerClient();
    try {
      for (const n of sizes) {
        clearWorkerSpatialCache();
        const doc = buildBenchmarkDoc(n);
        const docKey = `bench-${n}`;
        await worker.syncDoc(doc, docKey);

        // Verify intersection OSNAP works above 400 segments!
        const ixHit = await worker.queryOsnap([1.039, 1.039], undefined, { toleranceM: 0.25 }, docKey);
        expect(ixHit?.mode).toBe("intersection");
        expect(ixHit?.point[0]).toBeCloseTo(1.037, 6);
        expect(ixHit?.point[1]).toBeCloseTo(1.037, 6);

        // Verify arc-circle intersection
        const arcHit = await worker.queryOsnap([501.01, 500 + Math.sqrt(3) - 0.01], undefined, {
          toleranceM: 0.25,
          modes: ["intersection"],
        }, docKey);
        expect(arcHit?.mode).toBe("intersection");

        // Measure 25 cursor queries (persistent spatial index, zero doc re-clone)
        const timings: number[] = [];
        for (let q = 0; q < 25; q++) {
          const cx = (q % 5) * 3.0 + 1.02;
          const cy = Math.floor(q / 5) * 3.0 + 0.02;
          const t0 = performance.now();
          const h = await worker.queryOsnap([cx, cy], undefined, { toleranceM: 0.25 }, docKey);
          const t1 = performance.now();
          expect(h).not.toBeNull();
          timings.push(t1 - t0);
        }
        const medianMs = percentile(timings, 50);
        const p95Ms = percentile(timings, 95);
        expect(medianMs).toBeLessThanOrEqual(8);
        expect(p95Ms).toBeLessThanOrEqual(16);
      }
    } finally {
      worker.terminate();
      clearWorkerSpatialCache();
    }
  });

  it("supports split middle trim retaining BOTH pieces, stretch_entities with 6,000 -> 7,200 mm live dim update, and CAD modify ops", () => {
    const doc = createDefaultCadDocument();
    doc.walls = [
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
    doc.entities.push(
      {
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
      },
      { entity_id: "ln_target", kind: "line", layer: "0", start: [0, 0], end: [10, 0] },
      { entity_id: "cut_a", kind: "line", layer: "0", start: [3, -2], end: [3, 2] },
      { entity_id: "cut_b", kind: "line", layer: "0", start: [7, -2], end: [7, 2] },
      { entity_id: "ln_short", kind: "line", layer: "0", start: [0, 1], end: [1, 1] },
      { entity_id: "fa", kind: "line", layer: "0", start: [0, 5], end: [5, 5] },
      { entity_id: "fb", kind: "line", layer: "0", start: [4, 5], end: [4, 9] },
    );

    // 1. Stretch w_south 6,000 mm -> 7,200 mm => immediate associative Dimension2D update!
    const stretched = applyOpsLocally(doc, [
      { op: "stretch_entities", entity_ids: ["w_south"], dx: 1.2, dy: 0, endpoint_mode: "end" },
    ]);
    expect(stretched.walls![0].end).toEqual([7.2, 0]);
    const dimAfter = stretched.entities.find((e) => e.entity_id === "dim_south");
    expect(dimAfter?.kind).toBe("dimension");
    if (dimAfter?.kind === "dimension") {
      expect(dimAfter.p2).toEqual([7.2, 0]);
      expect(dimAfter.measured_value).toBeCloseTo(7.2, 6);
      expect(dimAfter.label_text).toBe("7.20 m");
    }

    // 2. Split middle trim: Line2D(0,0 -> 10,0) cut at x=3 and x=7 with pick=(5,0) retains BOTH pieces
    const trimmed = applyOpsLocally(stretched, [
      { op: "trim_entity", target_id: "ln_target", cutting_ids: ["cut_a", "cut_b"], pick_point: [5, 0] },
    ]);
    const targetPieces = trimmed.entities.filter(
      (e) => e.kind === "line" && Math.abs(e.start[1]) < 1e-6 && Math.abs(e.end[1]) < 1e-6,
    );
    expect(targetPieces).toHaveLength(2);
    expect(targetPieces[0]).toMatchObject({ start: [0, 0], end: [3, 0] });
    expect(targetPieces[1]).toMatchObject({ start: [7, 0], end: [10, 0] });

    // 3. Extend + Offset + Fillet
    const extended = applyOpsLocally(trimmed, [
      { op: "extend_entity", target_id: "ln_short", boundary_ids: ["cut_a"], pick_point: [1, 1] },
      { op: "offset_entity", entity_id: "cut_a", distance_m: 1.0, side_point: [4, 0] },
      { op: "fillet_entities", entity_id_a: "fa", entity_id_b: "fb", radius_m: 0.5 },
    ]);
    const lnShort = extended.entities.find((e) => e.entity_id === "ln_short");
    expect(lnShort?.kind === "line" && lnShort.end[0]).toBeCloseTo(3, 6);
    expect(extended.entities.some((e) => e.kind === "arc")).toBe(true);

    // 4. Parse STRETCH command alias (including inside_window + optional window bounds)
    const parsedStretch = parseCommandLine("S w_south 1.2,0 end");
    expect(parsedStretch.ops[0]).toMatchObject({
      op: "stretch_entities",
      entity_ids: ["w_south"],
      dx: 1.2,
      dy: 0,
      endpoint_mode: "end",
    });

    const parsedStretchWin = parseCommandLine("S w_south 1.2,0 inside_window 4,-1 8,1");
    expect(parsedStretchWin.ops[0]).toMatchObject({
      op: "stretch_entities",
      entity_ids: ["w_south"],
      dx: 1.2,
      dy: 0,
      endpoint_mode: "inside_window",
      window_min: [4, -1],
      window_max: [8, 1],
    });
  });

  it("computes walkable doorway/corridor egress paths in compute2DCodeSummary instead of straight-line shortcuts", () => {
    const doc = createDefaultCadDocument();
    // 12x6 outer perimeter with interior divider at x=6 having a doorway at y=5
    doc.walls = [
      { entity_id: "w_s", kind: "wall", layer: "A-WALL", start: [0, 0], end: [12, 0], thickness_m: 0.23 },
      { entity_id: "w_e", kind: "wall", layer: "A-WALL", start: [12, 0], end: [12, 6], thickness_m: 0.23 },
      { entity_id: "w_n", kind: "wall", layer: "A-WALL", start: [12, 6], end: [0, 6], thickness_m: 0.23 },
      { entity_id: "w_w", kind: "wall", layer: "A-WALL", start: [0, 6], end: [0, 0], thickness_m: 0.23 },
      { entity_id: "w_div", kind: "wall", layer: "A-WALL-INTR", start: [6, 0], end: [6, 6], thickness_m: 0.2 },
    ];
    doc.openings = [
      {
        entity_id: "d_int",
        kind: "opening",
        layer: "A-DOOR",
        host_wall_id: "w_div",
        opening_kind: "door",
        offset_m: 5.0,
        offset_reference: "start",
        width_m: 1.0,
        is_exit: false,
      },
      {
        entity_id: "d_exit",
        kind: "opening",
        layer: "A-DOOR",
        host_wall_id: "w_e",
        opening_kind: "door",
        offset_m: 1.5,
        offset_reference: "start",
        width_m: 1.2,
        is_exit: true,
      },
    ];
    doc.rooms = [
      {
        entity_id: "rm_west",
        kind: "room",
        layer: "A-AREA-IDEN",
        room_id: "rm_west",
        name: "West Office",
        polygon_xy: [
          [0, 0],
          [6, 0],
          [6, 6],
          [0, 6],
        ],
        area_m2: 36,
        perimeter_m: 20,
        ada_circle_center: [2, 1.5],
        ada_turning_circle_ok: true,
      },
    ];

    const summary = compute2DCodeSummary(doc);
    expect(summary.egressPaths).toHaveLength(1);
    const eg = summary.egressPaths[0];
    expect(eg.ok).toBe(true);
    // Straight line from (2, 1.5) to (12, 1.5) is 10.0 m; walkable path MUST go up through doorway at y=5 (~12.2+ m)
    expect(eg.length_m).toBeGreaterThan(11.2);
    expect(eg.points.length).toBeGreaterThanOrEqual(3);

    // Removing the interior doorway completely blocks the room -> egress ok=false
    doc.openings = [doc.openings[1]];
    const blockedSummary = compute2DCodeSummary(doc);
    expect(blockedSummary.egressPaths[0].ok).toBe(false);
    expect(blockedSummary.egressPaths[0].status).toBe("fail");
  });
});
