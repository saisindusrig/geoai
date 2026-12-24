import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  AntigravityStepChecklist,
  BespokeZoneDecompositionCard,
  DualAudienceEngineeringCard,
  DualAudienceSteelCard,
  EngineeringClarificationCard,
  EngineeringPlanCard,
  VerificationSummaryCard,
} from "./UniversalEngineeringCards";
import { formatToolBadgeLabel } from "@/lib/assistant-presentation";
import {
  consumePendingCatalogSelection,
  type DualAudienceReport,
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
    const sent = onApprove.mock.calls[0][0] as string;
    expect(sent).toContain("plan-cat-01");
    expect(sent).toContain(samplePlan.title);
    expect(sent).toContain("[CONCEPT_ASSUMPTION]");
    expect(sent).toContain("simulate_universal_blueprint");
    expect(sent).toContain("synthesize_universal_structure");
    window.removeEventListener("geoai:open-catalog", catalogListener);
  });

  it("rewrites self-sabotaging concept-plan-only approvePrompt into a full 3D synthesis prompt", () => {
    const onApprove = vi.fn();
    render(
      <EngineeringPlanCard
        plan={{
          ...samplePlan,
          approvePrompt:
            "Approve this concept plan only. Next, confirm native dimensions and the design basis so a UniversalStructureBlueprint can be composed.",
        }}
        onApprove={onApprove}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: /Approve Plan & Build 3D/i }));
    expect(onApprove).toHaveBeenCalledTimes(1);
    const sent = onApprove.mock.calls[0][0] as string;
    expect(sent).toContain("simulate_universal_blueprint");
    expect(sent).toContain("synthesize_universal_structure");
    expect(sent).not.toContain("concept plan only");
  });

  it("renders VerificationSummaryCard with 4-KPI strip, tabbed max-h-60 inspector, row.change, bearing fallback, compact disclaimer, & non-dirty toggles", () => {
    useProjectStore.getState().setUtilizationHeatmapEnabled(false);
    useProjectStore.getState().setXrayMode("off");
    const locateListener = vi.fn();
    window.addEventListener("geoai:locate-component", locateListener);

    const reportWithChangeAndFallback: UniversalVerificationReport = {
      ...sampleReport,
      summary: {
        ...sampleReport.summary,
        max_bearing_kpa: 0,
      },
      foundationChecks: [{ node_id: "F1", bearing_pressure_kpa: 96.2 }],
      autoSizingDiff: [
        ...sampleReport.autoSizingDiff!,
        {
          iteration: 2,
          member_id: "ear_truss_1",
          change: "SHS-100X100X5 -> SHS-150X150X6",
          reason: "Slenderness",
        },
      ],
      disclaimer:
        "Preliminary automated engineering calculation for concept coordination only — independent licensed structural engineer review and wet-stamp sign-off is required before construction.",
    };

    render(<VerificationSummaryCard report={reportWithChangeAndFallback} />);

    expect(screen.getByText("Equilibrium: VERIFIED")).toBeInTheDocument();
    expect(screen.getByText("FEA PASSED")).toBeInTheDocument();
    expect(screen.getByText("0.642")).toBeInTheDocument();
    expect(screen.getByText("H/625")).toBeInTheDocument();
    expect(screen.getByText("96.2 / 200 kPa")).toBeInTheDocument();

    // Tabbed details collapsed by default; expand via Details toggle
    expect(screen.queryByRole("tabpanel")).toBeNull();
    const detailsBtn = screen.getByRole("button", { name: /Details/i });
    expect(detailsBtn).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(detailsBtn);
    expect(detailsBtn).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText("9.45 mm")).toBeInTheDocument();
    expect(screen.getByText("68")).toBeInTheDocument();

    // Bounded max-h-60 scrollable tabpanel
    const tabpanel = screen.getByRole("tabpanel");
    expect(tabpanel.className).toContain("max-h-60");
    expect(tabpanel.className).toContain("overflow-y-auto");

    // Auto-Sizing Diff tab renders both legacy before/after and backend row.change with zero "— → —"
    fireEvent.click(screen.getByRole("tab", { name: /Auto-Sizing Diff/i }));
    expect(screen.getByText("arch_rib_1")).toBeInTheDocument();
    expect(screen.getByText("CHS-60X4 → SHS-150X150X6")).toBeInTheDocument();
    expect(screen.getByText("SHS-100X100X5 → SHS-150X150X6")).toBeInTheDocument();
    expect(screen.queryByText(/—\s*(?:->|→)\s*—/)).toBeNull();

    // Clicking element dispatches locate event
    fireEvent.click(screen.getByRole("button", { name: "arch_rib_1" }));
    expect(locateListener).toHaveBeenCalledTimes(1);
    expect((locateListener.mock.calls[0][0] as CustomEvent).detail).toBe("arch_rib_1");

    // Rebar & BBS tab shows weight and X-Ray Rebar display-only toggle
    fireEvent.click(screen.getByRole("tab", { name: /Rebar & BBS/i }));
    expect(screen.getByText(/1240.5 kg/)).toBeInTheDocument();
    const xrayBtn = screen.getByRole("button", { name: /X-Ray Rebar/i });
    fireEvent.click(xrayBtn);
    expect(useProjectStore.getState().xrayMode).toBe("concrete");

    // Compact disclaimer footer expands on demand
    expect(screen.queryByText(/wet-stamp sign-off/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Full disclaimer" }));
    expect(screen.getByText(/wet-stamp sign-off/)).toBeInTheDocument();

    // Display-only FEA DCR Heatmap icon toggle
    const heatmapBtn = screen.getByRole("button", { name: /FEA DCR Heatmap/i });
    expect(heatmapBtn).toHaveAttribute("aria-pressed", "false");
    fireEvent.click(heatmapBtn);
    expect(useProjectStore.getState().utilizationHeatmapEnabled).toBe(true);
    window.removeEventListener("geoai:locate-component", locateListener);
  });

  it("shows compact deduplicated blocked banner, INVALID DCR, and Fix in Chat CTA when equilibrium or QA fails", () => {
    const onRequestFix = vi.fn();
    const blockedReport: UniversalVerificationReport = {
      ...sampleReport,
      passed: false,
      status: "VERIFICATION_FAILED",
      summary: {
        ...sampleReport.summary,
        passed: false,
        singular: true,
        equilibrium_verified: false,
        max_member_dcr: 0,
        max_force_residual_kn: 26186.21,
      },
      equilibriumProof: {
        verified: false,
        max_force_residual_kn: 26186.21,
        max_moment_residual_knm: 120.5,
      },
      qaGate: {
        passed: false,
        summary: "Pre-Save BIM QA Gate blocked save (bim_clashes=1): Footings overlap by 500 mm",
        violations: [{ gate: "bim_clashes", code: "PAD_OVERLAP", message: "Footings overlap by 500 mm" }],
      },
    };
    render(<VerificationSummaryCard report={blockedReport} onRequestFix={onRequestFix} />);
    expect(screen.getByText(/MECHANISM \/ UNSTABLE · CANNOT SAVE/)).toBeInTheDocument();
    expect(screen.getByText("INVALID")).toBeInTheDocument();
    expect(screen.getByText("BLOCKED")).toBeInTheDocument();
    // Violation appears once without repeating the qaGate.summary paragraph above it
    expect(screen.getAllByText(/Footings overlap by 500 mm/)).toHaveLength(1);

    fireEvent.click(screen.getByRole("button", { name: "Fix in Chat" }));
    expect(onRequestFix).toHaveBeenCalledTimes(1);
    expect(onRequestFix.mock.calls[0][0]).toContain("singular/equilibrium failed");
  });

  it("renders EngineeringClarificationCard options, custom note, and dispatches confirmed choices or recommended defaults", () => {
    const onSubmit = vi.fn();
    render(
      <EngineeringClarificationCard
        clarification={{
          kind: "engineering_clarification",
          title: "Harbor Cable-Stayed Crossing Scope",
          contextSummary: "Unscaled aerial photo shows main cable-stayed bridge, lower walkway, and approach viaducts.",
          detectedAmbiguities: ["Unscaled aerial photograph", "Multiple structures in frame"],
          questions: [
            {
              id: "scope",
              question: "Which structures should be modeled?",
              options: ["Full Multi-Zone Crossing (Bridge + Viaduct + Walkway)", "Main Cable-Stayed Span Only"],
              recommendedIndex: 0,
            },
          ],
          nextActionAfterAnswers: "propose_engineering_plan",
        }}
        onSubmitAnswers={onSubmit}
      />,
    );

    expect(screen.getByText(/Unscaled aerial photograph/)).toBeInTheDocument();
    fireEvent.click(screen.getByText("Main Cable-Stayed Span Only"));
    fireEvent.change(screen.getByLabelText("Additional engineering note"), {
      target: { value: "Main span 300m, IRC 6 Class A" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Confirm & Continue/i }));
    expect(onSubmit).toHaveBeenCalledTimes(1);
    expect(onSubmit.mock.calls[0][0]).toContain("Main Cable-Stayed Span Only");
    expect(onSubmit.mock.calls[0][0]).toContain("Main span 300m, IRC 6 Class A");
  });

  it("renders Multi-Zone EngineeringPlanCard matrix and dispatches compose_mega_project on Approve", () => {
    const onApprove = vi.fn();
    render(
      <EngineeringPlanCard
        plan={{
          ...samplePlan,
          title: "Federated Harbor Crossing",
          complexityTier: "extreme_mega_project",
          executionEngine: "federated_mega_project",
          approvePrompt: "",
          zones: [
            {
              zone_id: "z1",
              title: "Twin-Pylon Cable-Stayed Bridge",
              engine: "master_structure",
              registry_or_assembly_hint: "cable-stayed bridge",
              dimensions_summary: "320m total, 160m main span",
            },
            {
              zone_id: "z2",
              title: "Operations Control Pavilion",
              engine: "universal_blueprint",
              dimensions_summary: "18m x 14m",
            },
          ],
        }}
        onApprove={onApprove}
      />,
    );

    expect(screen.getByText("MEGA-PROJECT")).toBeInTheDocument();
    expect(screen.getByText("Multi-Zone Federation")).toBeInTheDocument();
    expect(screen.getByText(/Twin-Pylon Cable-Stayed Bridge/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Approve Plan & Build 3D/i }));
    expect(onApprove).toHaveBeenCalledTimes(1);
    expect(onApprove.mock.calls[0][0]).toContain("compose_mega_project");
  });

  it("renders M5 Owner Summary Card and collapsible Licensed Engineer Deliverables with snake_case payload & Gate 1 .nc1 lock control", () => {
    expect(DualAudienceSteelCard).toBe(DualAudienceEngineeringCard);

    const verifiedReport: DualAudienceReport & { kind: string } = {
      kind: "dual_audience_steel_report",
      discipline: "steel",
      project_id: 7,
      revision_id: 1,
      owner_summary: {
        title: "20 m × 40 m PEB Industrial Warehouse",
        plain_english_overview: "A 20 m wide by 40 m long steel warehouse with 8 m clear eave height.",
        dimensions_summary: "20.0 m × 40.0 m × 8.0 m clear eave",
        footprint_width_m: 20.0,
        footprint_depth_m: 40.0,
        clear_height_m: 8.0,
        floors: 1,
        steel_tonnage_t: 42.6,
        foundation_summary: "RCC pedestals + stepped footings (12Ø @ 150 top, 16Ø @ 150 bottom mats)",
        readiness_state: "COMPUTATIONALLY_VERIFIED",
        readiness_label: "COMPUTATIONALLY_VERIFIED — Pending Licensed PE/SE Review",
        safety_status_plain: "All steel members and footings pass safety checks.",
        assumed_inputs: ["Soil bearing capacity 150 kPa ASSUMED pending site geotech report"],
        signoff_notice: "COMPUTATIONALLY_VERIFIED — Pending licensed PE/SE review and wet-stamp sign-off.",
      },
      engineer_deliverables: {
        design_code: "IS 800:2007",
        catalog_edition: "SP6_1964",
        ifc_schema: "IFC4X3",
        ifc4x3_pset: "Pset_StruvoIS800",
        solver_version: "steel-is800-v2.0.0",
        independent_verifier_passed: true,
        global_equilibrium_residual_kn: 0.0001,
        max_utilization_ratio: 0.846,
        audit_entries_count: 1,
        glb_available: true,
        ifc_available: true,
        dstv_nc1_url: "/api/projects/7/exports/model.nc1?revision_id=1",
        dstv_nc1_ready: true,
        gate1_locked: false,
        audit_entries: [
          {
            check_id: "steel_rafter_ltb",
            discipline: "STEEL",
            title: "ISMB 350 Rafter LTB",
            code_clause: "IS 800:2007 Cl. 8.2.2",
            demand: 171.0,
            capacity: 202.18,
            utilization_ratio: 0.846,
            status: "PASS",
            si_units: "kNm",
          },
        ],
        piece_mark_bom: [
          {
            piece_mark: "C-1",
            section: "ISHB 350",
            steel_grade: "E250BR",
            quantity: 14,
            total_length_m: 112.0,
            net_mass_kg: 8110.0,
            coating_spec: "Epoxy 120um",
          },
          {
            piece_mark: "B-1",
            section: "ISMB 350",
            steel_grade: "E250BR",
            quantity: 14,
            total_length_m: 140.0,
            net_mass_kg: 7336.0,
            coating_spec: "Epoxy 120um",
          },
        ],
      },
    };

    render(<DualAudienceEngineeringCard report={verifiedReport} />);

    // Owner Summary (plain-English metrics, readiness badge, ASSUMED warning, PE/SE notice)
    expect(screen.getByText(/20\.0 m × 40\.0 m/)).toBeInTheDocument();
    expect(screen.getByText(/42\.6\s*t/i)).toBeInTheDocument();
    expect(screen.getByText(/RCC pedestals/i)).toBeInTheDocument();
    expect(screen.getByTestId("readiness-badge")).toHaveTextContent(/COMPUTATIONALLY_VERIFIED/);
    expect(screen.getByText(/Soil bearing capacity 150 kPa ASSUMED/i)).toBeInTheDocument();
    expect(screen.getByText(/Pending licensed PE\/SE review and wet-stamp sign-off/i)).toBeInTheDocument();

    // Collapsible Licensed Engineer Deliverables starts collapsed, expands on click
    const toggleBtn = screen.getByRole("button", { name: /Engineer Deliverables|Licensed Engineer/i });
    expect(toggleBtn).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(toggleBtn);
    expect(toggleBtn).toHaveAttribute("aria-expanded", "true");

    expect(screen.getByText(/IS 800:2007 Cl\. 8\.2\.2/)).toBeInTheDocument();
    expect(screen.getByText(/171\.00 kNm/)).toBeInTheDocument();
    expect(screen.getByText("C-1")).toBeInTheDocument();
    expect(screen.getByText("ISHB 350")).toBeInTheDocument();
    expect(screen.getByText("8110.0")).toBeInTheDocument();

    const ifcBtn = screen.getByRole("button", { name: /IFC 4x3|Download IFC/i });
    const nc1Btn = screen.getByTestId("dstv-nc1-download-link");
    expect(ifcBtn).toBeEnabled();
    expect(nc1Btn).toBeEnabled();

    cleanup();

    // Gate 1 lock: PRELIMINARY readiness + gate1_locked=true + UR_max > 1.0 locks/disables DSTV .nc1 download cleanly
    const lockedReport: DualAudienceReport & { kind: string } = {
      ...verifiedReport,
      owner_summary: {
        ...verifiedReport.owner_summary,
        readiness_state: "PRELIMINARY",
        readiness_label: "PRELIMINARY",
      },
      engineer_deliverables: {
        ...verifiedReport.engineer_deliverables,
        max_utilization_ratio: 1.18,
        dstv_nc1_ready: false,
        gate1_locked: true,
        dstv_lock_reason: "Gate 1 locked: UR_max 1.18 > 1.0",
      },
    };
    render(<DualAudienceEngineeringCard report={lockedReport} />);
    expect(screen.getByTestId("readiness-badge")).toHaveTextContent(/PRELIMINARY/);
    fireEvent.click(screen.getByRole("button", { name: /Engineer Deliverables|Licensed Engineer/i }));
    const lockedNc1Btn = screen.getByTestId("dstv-nc1-locked-button");
    expect(lockedNc1Btn).toBeDisabled();
    expect(screen.getByTestId("dstv-lock-reason")).toHaveTextContent(/Gate 1 locked: UR_max 1\.18 > 1\.0/);
  });

  it("preserves explicit backend nextActionAfterAnswers on EngineeringClarificationCard instead of forcing propose_engineering_plan", () => {
    const onSubmitAnswers = vi.fn();
    render(
      <EngineeringClarificationCard
        clarification={{
          kind: "engineering_clarification",
          title: "Quick Plain-English Decisions Before Steel Design",
          contextSummary: "Answer these quick choices so we size the right steel building.",
          questions: [
            {
              id: "crane",
              question: "Will you have an overhead crane inside the building?",
              options: ["No overhead crane", "10 t crane"],
              recommendedIndex: 0,
            },
          ],
          nextActionAfterAnswers: "Call design_steel_structure with the chosen options.",
        }}
        onSubmitAnswers={onSubmitAnswers}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /Confirm & Continue/i }));
    expect(onSubmitAnswers).toHaveBeenCalledTimes(1);
    const sent = onSubmitAnswers.mock.calls[0][0] as string;
    expect(sent).toContain("Call design_steel_structure with the chosen options.");
    expect(sent).not.toContain("propose_engineering_plan");
  });

  it("unlocks EngineeringClarificationCard options on turnFailed while preserving selections", () => {
    const onSubmitAnswers = vi.fn();
    const clarification = {
      kind: "engineering_clarification" as const,
      title: "Bridge Span Choices",
      contextSummary: "Confirm span configuration",
      questions: [
        {
          id: "span",
          question: "Main span length?",
          options: ["60 m", "90 m"],
          recommendedIndex: 0,
        },
      ],
    };
    const { rerender } = render(
      <EngineeringClarificationCard
        clarification={clarification}
        onSubmitAnswers={onSubmitAnswers}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /90 m/i }));
    fireEvent.click(screen.getByRole("button", { name: /Confirm & Continue/i }));
    expect(screen.getByRole("button", { name: /Submitted choices/i })).toBeDisabled();

    rerender(
      <EngineeringClarificationCard
        clarification={clarification}
        turnFailed
        onSubmitAnswers={onSubmitAnswers}
      />,
    );

    const opt90 = screen.getByRole("button", { name: /90 m/i });
    expect(opt90).toBeEnabled();
    expect(opt90).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: /Confirm & Continue/i })).toBeEnabled();
  });

  it("renders Bespoke Zone Decomposition and Needs Specialist Review badge from canonical backend schemas", () => {
    const bespokeReport: DualAudienceReport = {
      discipline: "architecture",
      project_id: 42,
      revision_id: 1,
      owner_summary: {
        title: "Freeform Canopy Pavilion",
        plain_english_overview: "Sculptural doubly-curved steel shell canopy.",
        dimensions_summary: "24 m × 16 m × 9 m",
        readiness_state: "DETAILED",
        readiness_label: "Detailed Freeform",
        safety_status_plain: "Preliminary equilibrium verified; specialist peer review required.",
        assumed_inputs: ["Wind tunnel Cp distribution assumed from IS 875 Part 3"],
        signoff_notice: "Requires licensed structural engineer sign-off.",
      },
      zone_decomposition: [
        {
          zone_id: "zone_01_shell",
          title: "Sculpted Grid Canopy",
          occupancy_domain: "cultural_pavilion",
          morphology: "curved_shell",
          structural_system: "Diagrid hollow steel ribs",
          catalog_id: "arch_parametric_freeform_shell",
          variant_id: "FREEFORM-SHELL",
          profile: "freeform_shell",
          origin_m: [0, 0, 0],
          yaw_deg: 0,
          load_path_summary: "Shell ribs -> ring beam -> 4 Y-columns -> pile caps",
        },
      ],
      specialist_review_badges: [
        {
          code: "BESPOKE_AEROELASTIC_WIND",
          label: "Needs Specialist Review",
          discipline: "STRUCTURAL",
          reason: "Long-span doubly-curved canopy requires wind-tunnel aeroelastic verification.",
          check_ids: ["custom_aeroelastic_wind_tunnel"],
        },
      ],
      engineer_deliverables: {
        design_code: "IS 800:2007",
        catalog_edition: "SP6_1964",
        ifc_schema: "IFC4X3",
        solver_version: "1.0.0",
        independent_verifier_passed: true,
        global_equilibrium_residual_kn: 0.001,
        max_utilization_ratio: 0.72,
        audit_entries_count: 12,
        glb_available: true,
        ifc_available: true,
        dstv_nc1_ready: false,
        code_coverage_summary: [
          {
            code_id: "BESPOKE_FREEFORM_SUPPLEMENT",
            standard_name: "Bespoke Freeform Geometry Supplement",
            check_coverage: {
              shell_buckling_nonlinear: "PARTIAL",
              membrane_tension_ring: "SUPPORTED",
            },
            unsupported_reasons: {
              shell_buckling_nonlinear: "Non-linear shell buckling check requires specialist FEA verification.",
            },
          },
        ],
      },
    };

    render(<DualAudienceEngineeringCard report={bespokeReport} />);
    expect(screen.getByTestId("bespoke-zone-decomposition-card")).toBeInTheDocument();
    expect(screen.getByTestId("needs-specialist-review-badge")).toHaveTextContent(/Needs Specialist Review/i);
    expect(screen.getByText("Sculpted Grid Canopy")).toBeInTheDocument();
    expect(screen.getByText("arch_parametric_freeform_shell:FREEFORM-SHELL")).toBeInTheDocument();
    expect(screen.getByText(/curved_shell/i)).toBeInTheDocument();
    expect(screen.getByText(/Diagrid hollow steel ribs/i)).toBeInTheDocument();
    expect(screen.getByText(/Shell ribs -> ring beam -> 4 Y-columns -> pile caps/i)).toBeInTheDocument();
    expect(
      screen.getByText(/Long-span doubly-curved canopy requires wind-tunnel aeroelastic verification/i),
    ).toBeInTheDocument();
    expect(screen.getByText("custom_aeroelastic_wind_tunnel")).toBeInTheDocument();
    expect(
      screen.getByText(/Non-linear shell buckling check requires specialist FEA verification/i),
    ).toBeInTheDocument();

    render(
      <BespokeZoneDecompositionCard
        zones={[
          {
            zone_id: "z2",
            title: "Twisted Atrium Spine",
            morphology: "twisted_diagrid",
            structural_system: "Box-girder torsion core",
            load_path_summary: "Helix -> base ring -> mat slab",
          },
        ]}
        specialistBadges={[
          {
            code: "BESPOKE_TORSION_REVIEW",
            label: "Needs Specialist Review",
            discipline: "STRUCTURAL",
            reason: "Warping torsion beyond prismatic beam tables.",
            check_ids: ["warping_torsion_check"],
          },
        ]}
      />,
    );
    expect(screen.getByText("Twisted Atrium Spine")).toBeInTheDocument();
    expect(screen.getByText(/Warping torsion beyond prismatic beam tables/i)).toBeInTheDocument();
  });
});
