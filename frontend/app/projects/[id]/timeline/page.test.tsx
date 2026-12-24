// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import TimelinePage from "./page";

const m = vi.hoisted(() => ({
  projectId: 55,
  scenarioId: 10,
  selectScenario: vi.fn(),
  load: vi.fn(),
  design: {
    project_type: "building",
    summary: "2-storey warehouse",
    assumptions: ["Soil SBC 220 kPa assumed"],
    geometry: {},
    materials: {},
    layers: [],
    construction_sequence: ["Site Clearing & Excavation", "Foundations", "Superstructure", "Finishes"],
    risks: [],
    required_engineer_review: true,
    required_permissions: ["Municipal plan approval"],
    editable_model_revision_id: 77,
    editable_model_revision_number: 3,
  } as Record<string, unknown> | null,
  calc: {
    quantities: {},
    derived: {},
    timeline: {
      estimated_months_low: 6,
      estimated_months_medium: 8,
      estimated_months_high: 11,
    },
    cost_summary: {},
  } as Record<string, unknown> | null,
}));

vi.mock("next/navigation", () => ({
  useParams: () => ({ id: String(m.projectId) }),
}));

vi.mock("@/hooks/useProjectData", () => ({
  useProjectData: () => ({
    project: { id: m.projectId, name: "North Logistics Hub" },
    scenarios: [
      { id: 10, name: "Option A", status: "completed" },
      { id: 11, name: "Option B", status: "completed" },
    ],
    scenarioSummaries: [
      { scenario_id: 10, name: "Option A", status: "completed" },
      { scenario_id: 11, name: "Option B", status: "completed" },
    ],
    scenario: {
      id: m.scenarioId,
      name: "Option A",
      assumptions_json: ["Soil SBC 220 kPa assumed"],
    },
    selectScenario: m.selectScenario,
    design: m.design,
    calc: m.calc,
    summaryStats: {},
    loading: false,
    error: "",
    load: m.load,
  }),
}));

vi.mock("@/components/project-results/ProjectResultShell", () => ({
  default: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
}));

vi.mock("@/lib/toast", () => ({ toast: vi.fn() }));

describe("TimelinePage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    m.projectId = 55;
    m.scenarioId = 10;
    m.selectScenario.mockResolvedValue(true);
  });

  afterEach(() => {
    cleanup();
  });

  it("renders ReadinessAndOwnerBanner, ScenarioSelector, and staggered Gantt phase bars", async () => {
    render(<TimelinePage />);

    const banner = screen.getByRole("region", { name: "Design readiness and owner scope" });
    expect(banner).toBeVisible();
    expect(banner).toHaveTextContent("Scenario #10");
    expect(banner).toHaveTextContent("#77");
    expect(banner).toHaveTextContent("Needs Specialist Review");

    // Staggered Gantt bars: phase 0 starts at 0%, phase 1 at 25%, phase 2 at 50%, phase 3 at 75%
    const bar0 = screen.getByTestId("gantt-bar-0");
    const bar1 = screen.getByTestId("gantt-bar-1");
    const bar2 = screen.getByTestId("gantt-bar-2");
    const bar3 = screen.getByTestId("gantt-bar-3");
    expect(bar0.style.marginLeft).toBe("0%");
    expect(bar1.style.marginLeft).toBe("25%");
    expect(bar2.style.marginLeft).toBe("50%");
    expect(bar3.style.marginLeft).toBe("75%");
    expect(bar0.style.width).toBe("25%");

    // ScenarioSelector switches scenarios
    const selector = screen.getByTitle("Select a design scenario");
    fireEvent.change(selector, { target: { value: "11" } });
    await waitFor(() => {
      expect(m.selectScenario).toHaveBeenCalledWith(expect.objectContaining({ scenario_id: 11 }));
    });
  });
});
