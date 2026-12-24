import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it } from "vitest";
import Studio2DCanvasPane from "./Studio2DCanvasPane";
import { DualAudienceEngineeringCard } from "@/components/ai/UniversalEngineeringCards";
import { resolveModelUrls } from "@/lib/model-url-resolution";
import type { DualAudienceReport, Studio2DViewPayload, StudioRunPayload } from "@/lib/site-assistant";
import type { GeneratedFileInfo, ScenarioSummary } from "@/lib/types";
import { useProjectStore } from "@/stores/projectStore";

describe("Gate 2 Cross-Stack Contract Regressions", () => {
  beforeAll(() => {
    class ResizeObserverStub {
      observe() {}
      unobserve() {}
      disconnect() {}
    }
    globalThis.ResizeObserver = ResizeObserverStub as unknown as typeof ResizeObserver;
  });

  beforeEach(() => {
    useProjectStore.getState().resetStudioState();
  });

  afterEach(() => {
    cleanup();
  });

  it("renders positive-Y series curves inside the SVG viewBox instead of clipping them off-screen", () => {
    useProjectStore.getState().setActiveStudio("civil");
    const profileView: Studio2DViewPayload = {
      view_id: "civil-alignment-vertical-profile",
      studio_id: "civil",
      kind: "alignment_profile",
      title: "Vertical Alignment Profile",
      units: "m",
      bounds: [0, 98, 700, 112],
      series: [
        {
          id: "design_elev",
          label: "Design Elevation (m)",
          color: "#059669",
          points: [
            [0, 100],
            [350, 108],
            [700, 104],
          ],
        },
      ],
    };

    const { container } = render(<Studio2DCanvasPane view={profileView} />);
    const svg = screen.getByRole("img", { name: "Vertical Alignment Profile" });
    const vbParts = (svg.getAttribute("viewBox") || "").split(/\s+/).map(Number);
    expect(vbParts).toHaveLength(4);
    const [, vbY, , vbH] = vbParts;
    const vbYMin = vbY;
    const vbYMax = vbY + vbH;

    const polyline = container.querySelector("polyline");
    expect(polyline).not.toBeNull();
    const ys = (polyline?.getAttribute("points") || "")
      .trim()
      .split(/\s+/)
      .map((pair) => Number(pair.split(",")[1]));

    expect(ys.length).toBeGreaterThan(0);
    for (const py of ys) {
      expect(py).toBeGreaterThanOrEqual(vbYMin);
      expect(py).toBeLessThanOrEqual(vbYMax);
    }
  });

  it("preserves an assistant-generated active2dView when studioResults already holds views of the same kind", () => {
    const existingS0: Studio2DViewPayload = {
      view_id: "arch_plan_s0",
      studio_id: "architecture",
      kind: "plan",
      title: "Storey 0 Plan",
      units: "m",
      bounds: [0, 0, 24, 16],
      layers: [{ id: "walls", label: "Walls", color: "#0f766e", primitives: [{ type: "rect", x: 0, y: 0, w: 24, h: 16 }] }],
    };
    const requestedS1: Studio2DViewPayload = {
      view_id: "arch_plan_s1",
      studio_id: "architecture",
      kind: "plan",
      title: "Storey 1 Plan",
      units: "m",
      bounds: [0, 0, 24, 16],
      layers: [{ id: "walls", label: "Walls", color: "#0f766e", primitives: [{ type: "rect", x: 0, y: 0, w: 24, h: 16 }] }],
    };

    const st = useProjectStore.getState();
    st.setStudioResult("architecture", {
      studio_id: "architecture",
      project_id: 1,
      revision_id: 1,
      jurisdiction: "IN",
      solver_backend: "scipy_inprocess",
      readiness_state: "PRELIMINARY",
      readiness_blockers: [],
      compliance_claim_allowed: false,
      independent_verification: {
        verifier_id: "arch",
        verifier_version: "1.0",
        passed: true,
        global_equilibrium_residual_kn: 0,
        mass_reconciliation_rel_diff: 0,
        deltas: [],
        blockers: [],
      },
      bim_qa: { passed: true },
      governance: {
        readiness_state: "PRELIMINARY",
        readiness_blockers: [],
        compliance_claim_allowed: false,
        compliance_disclaimer: "Preliminary",
        assumed_inputs: [],
        code_coverage: [],
        audit_entries: [],
        independent_verification: {
          verifier_id: "arch",
          verifier_version: "1.0",
          passed: true,
          global_equilibrium_residual_kn: 0,
          mass_reconciliation_rel_diff: 0,
          deltas: [],
          blockers: [],
        },
        dependency_trace: [],
        solver_version: "1.0",
      },
      owner_summary: {},
      engineer_deliverables: {},
      metrics: {},
      overlays: {},
      views_2d: [existingS0],
      schedules: [],
      dirty_dag_nodes: [],
    } satisfies StudioRunPayload);

    // Simulate SiteAssistant studio_2d_sheet handler order
    st.setActive2dView(requestedS1);
    st.setActive2dViewKind(requestedS1.kind);

    expect(useProjectStore.getState().active2dView?.view_id).toBe("arch_plan_s1");
    render(<Studio2DCanvasPane />);
    expect(screen.getByRole("img", { name: "Storey 1 Plan" })).toBeInTheDocument();
  });

  it("does not render steel DSTV .nc1 fabrication lock controls on Civil, Architecture, or MEPF DualAudience reports", () => {
    const civilReport: DualAudienceReport & { kind: string; studio_id: string } = {
      kind: "dual_audience_report",
      studio_id: "civil",
      discipline: "civil",
      project_id: 7,
      revision_id: 1,
      owner_summary: {
        title: "Highway Corridor & Slope Stability",
        plain_english_overview: "A 700 m two-lane highway corridor.",
        dimensions_summary: "700 m length, 14 m width",
        footprint_width_m: 14,
        footprint_depth_m: 700,
        clear_height_m: 0,
        floors: 1,
        steel_tonnage_t: 0,
        foundation_summary: "Embankment subgrade",
        readiness_state: "PRELIMINARY",
        readiness_label: "PRELIMINARY",
        safety_status_plain: "Checks complete.",
        assumed_inputs: [],
        signoff_notice: "Pending licensed PE review.",
      },
      engineer_deliverables: {
        design_code: "IRC:73 / AASHTO",
        catalog_edition: "SP6_1964",
        ifc_schema: "IFC4X3",
        solver_version: "1.0.0",
        independent_verifier_passed: true,
        global_equilibrium_residual_kn: 0,
        max_utilization_ratio: 0.72,
        audit_entries_count: 0,
        glb_available: true,
        ifc_available: true,
        dstv_nc1_ready: false,
        gate1_locked: true,
      },
    };

    render(<DualAudienceEngineeringCard report={civilReport} />);
    fireEvent.click(screen.getByRole("button", { name: /Licensed Engineer Deliverables/i }));
    expect(screen.queryByTestId("dstv-nc1-locked-button")).toBeNull();
    expect(screen.queryByTestId("dstv-nc1-download-link")).toBeNull();
  });

  it("renders inline SVG structural steel connection detail sheets cleanly inside Studio2DCanvasPane", () => {
    useProjectStore.getState().setActiveStudio("structural");
    const eaveDetailView: Studio2DViewPayload = {
      view_id: "steel-moment-eave-detail",
      studio_id: "structural",
      kind: "section",
      title: "(3) Moment Eave Haunch Connection",
      units: "mm",
      bounds: [0, 0, 1100, 680],
      svg: '<svg viewBox="0 0 1100 680" xmlns="http://www.w3.org/2000/svg"><text x="40" y="50">MOMENT EAVE HAUNCH CONNECTION</text></svg>',
    };
    useProjectStore.getState().setActive2dView(eaveDetailView);
    render(<Studio2DCanvasPane view={eaveDetailView} />);
    expect(screen.getByText("MOMENT EAVE HAUNCH CONNECTION")).toBeInTheDocument();
  });

  it("never falls back to another scenario GLB when the active scenario has no matching model and scopes by revisionId", () => {
    const otherSummary = {
      scenario_id: 8,
      name: "Other Scenario",
      status: "completed",
      created_at: "2026-10-01T00:00:00Z",
      model_url: "http://localhost:8000/files/scenario_8/model.glb",
    } as ScenarioSummary;
    const activeSummary = {
      scenario_id: 4,
      name: "Active Empty Scenario",
      status: "completed",
      created_at: "2026-10-02T00:00:00Z",
      model_url: null,
    } as ScenarioSummary;

    const noLeak = resolveModelUrls({
      scenarioId: 4,
      activeSummary,
      scenarioSummaries: [otherSummary, activeSummary],
      projectFiles: [
        { id: 1, file_type: "glb", file_url: "http://localhost:8000/files/scenario_8/model.glb", scenario_id: 8, created_at: "" } as GeneratedFileInfo,
      ],
    });
    expect(noLeak.modelUrl).toBeNull();
    expect(noLeak.modelSource).toBeNull();

    const scoped = resolveModelUrls({
      scenarioId: 4,
      revisionId: 12,
      projectFiles: [
        { id: 2, file_type: "glb", file_url: "http://localhost:8000/files/rev_11.glb", scenario_id: 4, model_revision_id: 11, created_at: "" } as GeneratedFileInfo & { model_revision_id?: number },
        { id: 3, file_type: "glb", file_url: "http://localhost:8000/files/rev_12.glb", scenario_id: 4, model_revision_id: 12, created_at: "" } as GeneratedFileInfo & { model_revision_id?: number },
      ],
    });
    expect(scoped.modelUrl).toBe("http://localhost:8000/files/rev_12.glb");
    expect(scoped.revisionId).toBe(12);
  });
});
