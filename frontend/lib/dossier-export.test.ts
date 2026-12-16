import { describe, expect, it, vi } from "vitest";
import {
  buildEngineeringDossierMarkdown,
  formatAutoSizingChange,
  resolveMaxBearingKpa,
} from "./dossier-export";
import {
  fillCanvasWhite,
  isCanvasBlankOrUniformlyDark,
  type AssistantTask,
  type EngineeringPlanArtifact,
  type UniversalVerificationReport,
} from "./site-assistant";

function makePlan(overrides: Partial<EngineeringPlanArtifact> = {}): EngineeringPlanArtifact {
  return {
    kind: "engineering_plan",
    planId: "plan-cat-99",
    title: "Feline Pavilion",
    projectBrief: "Cat pavilion brief.",
    morphologyDecomposition: ["Arched ribs", "Folded ears"],
    structuralSystem: "Steel portal arches & space-frame ears",
    loadPath: ["Shell -> Ribs -> Columns -> Pile Caps"],
    universalComponents: [
      { role: "arch_rib", catalog_id: "str_steel_hollow_section", variant_id: "SHS-150X150X6", rationale: "Arch" },
    ],
    designCode: "IS 456 / IS 800",
    loadCases: ["ULS-1"],
    assumptionsAndUnknowns: ["ASSUMED_GEOTECH_DEFAULT (200 kPa)"],
    verificationCriteria: ["DCR <= 1.0"],
    approvePrompt: "Approved",
    disclaimer: "Preliminary automated engineering calculation.",
    ...overrides,
  };
}

function makeReport(overrides: Partial<UniversalVerificationReport> = {}): UniversalVerificationReport {
  return {
    kind: "universal_blueprint_simulation",
    passed: true,
    status: "VERIFIED",
    title: "Feline Pavilion",
    designCode: "IS 456 / IS 800",
    verificationDigest: "digest-abc-123",
    soilBearingKpa: 200,
    soilBearingSource: "ASSUMED_GEOTECH_DEFAULT",
    equilibriumProof: { verified: true, max_force_residual_kn: 0.001 },
    summary: {
      max_member_dcr: 0.65,
      max_deflection_mm: 8.2,
      max_bearing_kpa: 95.4,
      soil_bearing_kpa: 200,
      soil_bearing_source: "ASSUMED_GEOTECH_DEFAULT",
      universal_component_count: 14,
      overturning_fs: 2.8,
      sliding_fs: 2.3,
    },
    stability: { overturning_fs: 2.8, sliding_fs: 2.3 },
    autoSizingDiff: [],
    disclaimer: "Preliminary automated engineering calculation.",
    ...overrides,
  };
}

describe("buildEngineeringDossierMarkdown", () => {
  it("deduplicates matching engineering_plan and verification_report artifacts within a turn", () => {
    const plan = makePlan();
    const report = makeReport();
    const tasks: AssistantTask[] = [
      {
        id: "t-1",
        status: "SUCCEEDED",
        model: "moonshotai/Kimi-K3.1-Pro",
        request: {
          page: "/projects/51/workspace",
          project_id: 51,
          revision_id: 1,
          selected_ids: [],
          dirty: false,
          model: "moonshotai/Kimi-K3.1-Pro",
          message: "Plan and verify",
        },
        reply: "Done.",
        events: [
          // Both tool_result and engineering_plan SSE event emitted in the same turn
          { type: "tool_result", name: "propose_engineering_plan", ok: true, result: plan as unknown as Record<string, unknown> },
          { type: "engineering_plan", plan },
          // Both simulate_universal_blueprint tool_result, verification_report event, and synthesize wrapper referencing same report
          { type: "tool_result", name: "simulate_universal_blueprint", ok: true, result: report as unknown as Record<string, unknown> },
          { type: "verification_report", report },
          {
            type: "tool_result",
            name: "synthesize_universal_structure",
            ok: true,
            result: { kind: "review_proposal", verificationReport: report },
          },
        ],
      },
    ];

    const md = buildEngineeringDossierMarkdown({ projectId: 51, threadTitle: "Cat Pavilion", tasks });
    const planMatches = md.match(/### Engineering Plan Artifact: Feline Pavilion/g) || [];
    const reportMatches = md.match(/### FEA Verification Report: Feline Pavilion/g) || [];
    expect(planMatches).toHaveLength(1);
    expect(reportMatches).toHaveLength(1);
  });

  it("formats row.change without '— -> —' and resolves real bearing_pressure_kpa from foundationChecks", () => {
    const report = makeReport({
      summary: {
        max_member_dcr: 0.72,
        max_deflection_mm: 6.1,
        max_bearing_kpa: 0,
        soil_bearing_kpa: 200,
        soil_bearing_source: "ASSUMED_GEOTECH_DEFAULT",
      },
      foundationChecks: [
        { node_id: "N1", bearing_pressure_kpa: 118.6, sbc_kpa: 200 },
        { node_id: "N2", service_compression_kn: 310, cap_width_m: 1.5, cap_length_m: 1.5 },
      ],
      autoSizingDiff: [
        { iteration: 1, member_id: "M_ARCH_1", change: "SHS-150X150X6 -> ISMB-300", reason: "Combined DCR > 1.0" },
        { iteration: 2, member_id: "M_RIB_2", before: "CHS-114X5", after: "CHS-168X6", reason: "Deflection" },
      ],
    });

    expect(formatAutoSizingChange(report.autoSizingDiff![0], "→")).toBe("SHS-150X150X6 → ISMB-300");
    expect(resolveMaxBearingKpa(report)).toBeCloseTo(310 / 2.25, 2);

    const tasks: AssistantTask[] = [
      {
        id: "t-2",
        status: "SUCCEEDED",
        model: "moonshotai/Kimi-K3.1-Pro",
        request: {
          page: "/projects/51/workspace",
          project_id: 51,
          revision_id: 61,
          selected_ids: [],
          dirty: false,
          model: "moonshotai/Kimi-K3.1-Pro",
          message: "Generate 3d",
        },
        reply: "Verified.",
        events: [{ type: "verification_report", report }],
      },
    ];

    const md = buildEngineeringDossierMarkdown({ projectId: 51, tasks });
    expect(md).toContain("SHS-150X150X6 -> ISMB-300");
    expect(md).toContain("CHS-114X5 -> CHS-168X6");
    expect(md).not.toContain("— -> —");
    expect(md).toContain("137.8 / 200 kPa");
    expect(md).not.toContain("0.0 / 200 kPa");
  });
});

describe("canvas dark/transparent guards", () => {
  function mockCtx(rgbaPixels: number[]): CanvasRenderingContext2D {
    const fillRect = vi.fn();
    return {
      fillStyle: "",
      fillRect,
      getImageData: () => ({
        data: new Uint8ClampedArray(rgbaPixels),
      }),
    } as unknown as CanvasRenderingContext2D;
  }

  it("fillCanvasWhite paints solid #ffffff background rectangle", () => {
    const ctx = mockCtx([]);
    fillCanvasWhite(ctx, 320, 240);
    expect(ctx.fillStyle).toBe("#ffffff");
    expect(ctx.fillRect).toHaveBeenCalledWith(0, 0, 320, 240);
  });

  it("isCanvasBlankOrUniformlyDark detects transparent or dark uniform WebGL frames and allows lit scenes", () => {
    // 2x2 all transparent
    expect(isCanvasBlankOrUniformlyDark(mockCtx([0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]), 2, 2)).toBe(true);
    // 2x2 uniform dark #1e293b (Cesium baseColor fallback)
    expect(
      isCanvasBlankOrUniformlyDark(
        mockCtx([30, 41, 59, 255, 30, 41, 59, 255, 30, 41, 59, 255, 30, 41, 59, 255]),
        2,
        2,
      ),
    ).toBe(true);
    // 2x2 lit map/drawing scene (white paper + dark linework)
    expect(
      isCanvasBlankOrUniformlyDark(
        mockCtx([255, 255, 255, 255, 245, 245, 245, 255, 30, 30, 30, 255, 255, 255, 255, 255]),
        2,
        2,
      ),
    ).toBe(false);
  });
});
