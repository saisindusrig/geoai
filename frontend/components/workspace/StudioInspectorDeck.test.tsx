import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import StudioInspectorDeck from "./StudioInspectorDeck";
import * as siteAssistant from "@/lib/site-assistant";
import { useProjectStore } from "@/stores/projectStore";

vi.mock("@/lib/toast", () => ({
  toast: vi.fn(),
}));

function buildMockRunPayload(
  studioId: siteAssistant.StudioId,
  jurisdiction: siteAssistant.StudioJurisdiction,
): siteAssistant.StudioRunPayload {
  return {
    studio_id: studioId,
    project_id: 21,
    revision_id: 105,
    jurisdiction,
    solver_backend: "scipy_inprocess",
    geometry_backend: "trimesh",
    readiness_state: "COMPUTATIONALLY_VERIFIED",
    readiness_blockers: [],
    compliance_claim_allowed: true,
    independent_verification: {
      verifier_id: `${studioId}-independent-verifier`,
      verifier_version: "1.0.0",
      passed: true,
      global_equilibrium_residual_kn: 0.0,
      mass_reconciliation_rel_diff: 0.0,
      deltas: [],
      blockers: [],
    },
    bim_qa: {
      passed: true,
      release_status: "READY",
    },
    governance: {
      readiness_state: "COMPUTATIONALLY_VERIFIED",
      readiness_blockers: [],
      compliance_claim_allowed: true,
      compliance_disclaimer: "Computational check complete; PE sign-off pending.",
      assumed_inputs: [],
      code_coverage: [],
      audit_entries: [],
      independent_verification: {
        verifier_id: `${studioId}-independent-verifier`,
        verifier_version: "1.0.0",
        passed: true,
        global_equilibrium_residual_kn: 0.0,
        mass_reconciliation_rel_diff: 0.0,
        deltas: [],
        blockers: [],
      },
      dependency_trace: [],
      solver_version: "1.0.0",
    },
    owner_summary: {},
    engineer_deliverables: {},
    metrics: {
      max_utilization: 0.64,
      safety_factor: 1.85,
    },
    overlays: {},
    views_2d: [],
    schedules: [],
    dirty_dag_nodes: [],
  };
}

describe("StudioInspectorDeck", () => {
  beforeEach(() => {
    useProjectStore.getState().resetStudioState();
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("renders studio-scoped solver forms across all 4 studios", () => {
    const { rerender } = render(<StudioInspectorDeck projectId={21} />);

    expect(screen.getByText("Architecture Studio Solver")).toBeInTheDocument();
    expect(screen.getByLabelText("Floors")).toBeInTheDocument();
    expect(screen.getByLabelText("Occupancy")).toBeInTheDocument();

    useProjectStore.getState().setActiveStudio("structural");
    rerender(<StudioInspectorDeck projectId={21} />);
    expect(screen.getByText("Structural Studio Solver")).toBeInTheDocument();
    expect(screen.getByLabelText("Primary span (m)")).toBeInTheDocument();
    expect(screen.getByLabelText("Seismic zone / SDC")).toBeInTheDocument();

    useProjectStore.getState().setActiveStudio("mepf");
    rerender(<StudioInspectorDeck projectId={21} />);
    expect(screen.getByText("MEPF Studio Solver")).toBeInTheDocument();
    expect(screen.getByLabelText("Cooling setpoint (°C)")).toBeInTheDocument();
    expect(screen.getByLabelText("Fire hazard class")).toBeInTheDocument();

    useProjectStore.getState().setActiveStudio("civil");
    rerender(<StudioInspectorDeck projectId={21} />);
    expect(screen.getByText("Civil & Infra Studio Solver")).toBeInTheDocument();
    expect(screen.getByLabelText("Design speed (km/h)")).toBeInTheDocument();
    expect(screen.getByLabelText("Friction angle φ (°)")).toBeInTheDocument();
  });

  it("updates jurisdiction selector (IN | US | EU | UK) and dispatches Run Studio Solver", async () => {
    useProjectStore.getState().setActiveStudio("civil");
    const runSpy = vi
      .spyOn(siteAssistant, "runStudioEngine")
      .mockImplementation(async (_projectId, studioId, body) =>
        buildMockRunPayload(studioId, body?.jurisdiction ?? "IN"),
      );

    const onResult = vi.fn();
    render(<StudioInspectorDeck projectId={21} onResult={onResult} />);

    const jurSelect = screen.getByLabelText("Jurisdiction") as HTMLSelectElement;
    expect(Array.from(jurSelect.options).map((o) => o.value)).toEqual(["IN", "US", "EU", "UK"]);
    fireEvent.change(jurSelect, { target: { value: "US" } });
    expect(useProjectStore.getState().studioJurisdiction).toBe("US");

    fireEvent.change(screen.getByLabelText("Design speed (km/h)"), { target: { value: "100" } });
    fireEvent.change(screen.getByLabelText("Engineering brief"), {
      target: { value: "Design 2-lane highway with 6m braced cut" },
    });

    fireEvent.click(screen.getByRole("button", { name: "Run Civil & Infra Solver" }));

    await waitFor(() => {
      expect(runSpy).toHaveBeenCalledWith(21, "civil", {
        jurisdiction: "US",
        prompt: "Design 2-lane highway with 6m braced cut",
        parameters: expect.objectContaining({ design_speed_kmh: 100 }),
        persist_revision: true,
      });
    });

    await waitFor(() => {
      expect(onResult).toHaveBeenCalledTimes(1);
    });

    const summary = screen.getByTestId("studio-run-summary");
    expect(summary).toHaveTextContent("COMPUTATIONALLY_VERIFIED");
    expect(summary).toHaveTextContent("Verifier: PASSED");
    expect(summary).toHaveTextContent("BIM QA: PASS");
    expect(summary).toHaveTextContent("scipy_inprocess");
    expect(summary).toHaveTextContent("0.64");
  });

  it("shows an error alert when dispatched without a saved projectId", async () => {
    render(<StudioInspectorDeck />);
    fireEvent.click(screen.getByRole("button", { name: "Run Architecture Solver" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Save or open a project before running the studio solver.");
  });

  it("clears stale error alerts on studio switch, accepts default MEPF occupants=80, and dispatches scenarioId", async () => {
    const events: CustomEvent[] = [];
    const onUpdated = (ev: Event) => events.push(ev as CustomEvent);
    window.addEventListener("geoai:model-updated", onUpdated);

    const runSpy = vi.spyOn(siteAssistant, "runStudioEngine").mockResolvedValue({
      ...buildMockRunPayload("mepf", "IN"),
      scenario_id: 42,
      revision_id: 109,
    });

    render(<StudioInspectorDeck projectId={21} scenarioId={8} />);
    useProjectStore.getState().setActiveStudio("architecture");

    // Trigger an error in Architecture, then switch to MEPF and verify error clears
    runSpy.mockRejectedValueOnce(new Error("Architecture sample failure"));
    fireEvent.click(screen.getByRole("button", { name: "Run Architecture Solver" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Architecture sample failure");

    useProjectStore.getState().setActiveStudio("mepf");
    await waitFor(() => {
      expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    });

    // Default MEPF occupants=80 must pass HTML5 step/constraint validation cleanly
    const occInput = screen.getByLabelText("Occupants") as HTMLInputElement;
    expect(occInput.value).toBe("80");
    expect(occInput.checkValidity()).toBe(true);

    fireEvent.click(screen.getByRole("button", { name: "Run MEPF Solver" }));
    await waitFor(() => {
      expect(runSpy).toHaveBeenLastCalledWith(21, "mepf", expect.objectContaining({ scenario_id: 8 }));
    });
    await waitFor(() => {
      expect(events.length).toBeGreaterThanOrEqual(1);
    });
    expect(events[events.length - 1].detail).toEqual(
      expect.objectContaining({
        projectId: 21,
        scenarioId: 42,
        revisionId: 109,
        forceRefresh: true,
      }),
    );

    window.removeEventListener("geoai:model-updated", onUpdated);
  });
});
