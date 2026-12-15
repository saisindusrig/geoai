import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  AntigravityStepChecklist,
  EngineeringPlanCard,
  VerificationSummaryCard,
} from "./UniversalEngineeringCards";
import { formatToolBadgeLabel } from "@/lib/assistant-presentation";
import {
  consumePendingCatalogSelection,
  type EngineeringPlanArtifact,
  type StepPlanItem,
  type UniversalVerificationReport,
} from "@/lib/site-assistant";
import { useProjectStore } from "@/stores/projectStore";

afterEach(cleanup);

const samplePlan: EngineeringPlanArtifact = {
  kind: "engineering_plan",
  planId: "plan-cat-01",
  projectId: 7,
  title: "Sculptural Cat-Shaped Steel & Glass Pavilion",
  projectBrief: "10m × 7m clear-span sculptural pavilion with twin triangulated ear trusses.",
  morphologyDecomposition: [
    "Primary Steel Portal Arch Spine (SHS-150x150x6)",
    "Twin Triangulated Steel Ear Trusses",
    "Thickened Glass Facade Shell & Reinforced Pad Footings",
  ],
  structuralSystem: "Triangulated 3D Space-Frame",
  loadPath: ["Facade Shell", "Portal Ribs", "Base Plates", "RCC Pad Footings", "Soil Subgrade"],
  universalComponents: [
    {
      role: "Primary arch ribs",
      catalog_id: "str_steel_hollow_section",
      variant_id: "SHS-150X150X6",
      rationale: "High biaxial buckling resistance",
    },
    {
      role: "Foundations",
      catalog_id: "geo.foundation.pad_footing",
      variant_id: null,
      rationale: "Spread footing transfer to subgrade",
    },
  ],
  designCode: "IS 456 / IS 800",
  loadCases: ["ULS-1 (1.5 DL + 1.5 LL)", "ULS-2 (1.2 DL + 1.2 LL + 1.2 WL)"],
  assumptionsAndUnknowns: [
    "Soil bearing capacity 200 kPa is ASSUMED_GEOTECH_DEFAULT until geotech report is supplied.",
  ],
  verificationCriteria: ["Global equilibrium residual <= 0.1%", "Max member DCR <= 1.0"],
  approvePrompt: "Approved engineering plan for Cat Pavilion. Build and verify 3D model.",
  disclaimer:
    "Preliminary automated engineering calculation for concept coordination only.",
};

const sampleReport: UniversalVerificationReport = {
  kind: "universal_blueprint_simulation",
  projectId: 7,
  verificationDigest: "abc123def456",
  passed: true,
  status: "PASSED",
  title: "Sculptural Cat-Shaped Steel & Glass Pavilion",
  structuralSystem: "Triangulated 3D Space-Frame",
  designCode: "IS 456 / IS 800",
  summary: {
    passed: true,
    status: "PASSED",
    iterations_run: 2,
    equilibrium_verified: true,
    max_force_residual_kn: 0.0004,
    max_moment_residual_knm: 0.0012,
    max_member_dcr: 0.642,
    max_footing_util: 0.48,
    max_deflection_mm: 9.45,
    max_bearing_kpa: 96.2,
    overturning_fs: 4.82,
    sliding_fs: 3.15,
    drift_ratio: 0.0016,
    soil_bearing_kpa: 200,
    soil_bearing_source: "ASSUMED_GEOTECH_DEFAULT",
    universal_component_count: 68,
  },
  equilibriumProof: {
    verified: true,
    max_force_residual_kn: 0.0004,
    max_moment_residual_knm: 0.0012,
  },
  stability: {
    passed: true,
    overturning_fs: 4.82,
    sliding_fs: 3.15,
    drift_ratio: 0.0016,
  },
  autoSizingDiff: [
    {
      iteration: 1,
      member_id: "arch_rib_1",
      before: "CHS-60X4",
      after: "SHS-150X150X6",
      reason: "Combined Axial + Flexure DCR 1.42 -> 0.64",
    },
  ],
  rebarSummary: {
    cage_count: 6,
    unique_bar_marks: 14,
    total_weight_kg: 1240.5,
    release_status: "RELEASE_READY",
  },
  universalComponentCount: 68,
  soilBearingKpa: 200,
  soilBearingSource: "ASSUMED_GEOTECH_DEFAULT",
  warnings: ["Soil bearing capacity (200 kPa) is ASSUMED_GEOTECH_DEFAULT."],
  disclaimer:
    "Preliminary automated engineering calculation — requires licensed SE review.",
};

describe("UniversalEngineeringCards & Assistant Presentation", () => {
  it("maps new Antigravity engineering tools to human-readable labels", () => {
    expect(formatToolBadgeLabel("propose_engineering_plan")).toBe("Prepared Engineering Plan Artifact");
    expect(formatToolBadgeLabel("simulate_universal_blueprint")).toBe("Simulated & auto-sized 3D Universal Blueprint");
    expect(formatToolBadgeLabel("synthesize_universal_structure")).toBe("Prepared verified 3D synthesis proposal");
  });

  it("renders AntigravityStepChecklist with round counter and statuses", () => {
    const steps: StepPlanItem[] = [
      { id: "s1", title: "Inspect site & Universal Library", status: "done" },
      { id: "s2", title: "Run 3D FEA & auto-sizing", status: "in_progress" },
      { id: "s3", title: "Propose verified 3D synthesis", status: "pending" },
    ];
    render(<AntigravityStepChecklist steps={steps} round={2} maxRounds={12} active />);
    expect(screen.getByText("1/3 done")).toBeInTheDocument();
    expect(screen.getByText("Round 2/12")).toBeInTheDocument();
    expect(screen.getByText("Run 3D FEA & auto-sizing")).toBeInTheDocument();
  });

  it("renders EngineeringPlanCard and triggers 1-click Approve Plan & Build 3D, refine chips, and clickable catalog_id", () => {
    const onApprove = vi.fn();
    const onRefine = vi.fn();
    const catalogListener = vi.fn();
    window.addEventListener("geoai:open-catalog", catalogListener);

    render(<EngineeringPlanCard plan={samplePlan} onApprove={onApprove} onRefine={onRefine} />);

    expect(screen.getByText("Sculptural Cat-Shaped Steel & Glass Pavilion")).toBeInTheDocument();
    expect(screen.getByText("Primary Steel Portal Arch Spine (SHS-150x150x6)")).toBeInTheDocument();
    expect(screen.getByText(/str_steel_hollow_section/)).toBeInTheDocument();
    expect(screen.getByText(/ASSUMED_GEOTECH_DEFAULT/)).toBeInTheDocument();
    expect(screen.getByText(/Preliminary automated engineering calculation/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /str_steel_hollow_section/i }));
    expect(catalogListener).toHaveBeenCalledTimes(1);
    expect((catalogListener.mock.calls[0][0] as CustomEvent).detail).toEqual({
      catalogId: "str_steel_hollow_section",
      variantId: "SHS-150X150X6",
    });
    expect(consumePendingCatalogSelection()).toEqual({
      catalogId: "str_steel_hollow_section",
      variantId: "SHS-150X150X6",
    });

    fireEvent.click(screen.getByRole("button", { name: "Switch to pile caps" }));
    expect(onRefine).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole("button", { name: /Approve Plan & Build 3D/i }));
    expect(onApprove).toHaveBeenCalledTimes(1);
    expect(onApprove).toHaveBeenCalledWith(samplePlan.approvePrompt);
    window.removeEventListener("geoai:open-catalog", catalogListener);
  });

  it("renders VerificationSummaryCard with Equilibrium, DCR, Deflection, Drift, Footing vs SBC, Auto-Sizing Diff, heatmap toggle, & locate dispatch", () => {
    useProjectStore.getState().setUtilizationHeatmapEnabled(false);
    const locateListener = vi.fn();
    window.addEventListener("geoai:locate-component", locateListener);

    render(<VerificationSummaryCard report={sampleReport} />);

    expect(screen.getByText("Equilibrium: VERIFIED")).toBeInTheDocument();
    expect(screen.getByText("FEA PASSED")).toBeInTheDocument();
    expect(screen.getByText("0.642")).toBeInTheDocument();
    expect(screen.getByText("9.45 mm")).toBeInTheDocument();
    expect(screen.getByText("H/625")).toBeInTheDocument();
    expect(screen.getByText("96.2 / 200 kPa")).toBeInTheDocument();
    expect(screen.getByText("68")).toBeInTheDocument();
    expect(screen.getByText("arch_rib_1")).toBeInTheDocument();
    expect(screen.getByText("CHS-60X4 → SHS-150X150X6")).toBeInTheDocument();
    expect(screen.getByText(/1240.5 kg/)).toBeInTheDocument();
    expect(screen.getByText(/Preliminary automated engineering calculation/)).toBeInTheDocument();

    const heatmapBtn = screen.getByRole("button", { name: /FEA DCR Heatmap/i });
    expect(heatmapBtn).toHaveAttribute("aria-pressed", "false");
    fireEvent.click(heatmapBtn);
    expect(useProjectStore.getState().utilizationHeatmapEnabled).toBe(true);

    fireEvent.click(screen.getByRole("button", { name: "arch_rib_1" }));
    expect(locateListener).toHaveBeenCalledTimes(1);
    expect((locateListener.mock.calls[0][0] as CustomEvent).detail).toBe("arch_rib_1");
    window.removeEventListener("geoai:locate-component", locateListener);
  });
});
