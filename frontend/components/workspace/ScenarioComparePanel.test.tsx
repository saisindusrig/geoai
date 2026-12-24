import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import ScenarioComparePanel from "./ScenarioComparePanel";
import type { ScenarioCompareResult, ScenarioSummary } from "@/lib/types";

afterEach(cleanup);

const SUMMARIES: ScenarioSummary[] = [
  {
    scenario_id: 1,
    name: "Base Alignment",
    status: "ready",
    created_at: "2026-01-01T00:00:00Z",
  },
  {
    scenario_id: 2,
    name: "Viaduct Variant",
    status: "ready",
    created_at: "2026-01-02T00:00:00Z",
  },
];

const RESULT: ScenarioCompareResult = {
  project_id: 101,
  scenario_ids: [1, 2],
  rows: [
    {
      scenario_id: 1,
      name: "Base Alignment",
      cost_total: 12000000,
      validation_score: 88,
      validation_status: "PASS",
      length_m: 320,
      lanes: 4,
      width_m: 15,
      max_grade_percent: 3.2,
      geometry_mode: "3d",
      elevation_mode: "terrain",
      warning_count: 1,
      error_count: 0,
      recommendations: ["Check bearing pad shear."],
    },
    {
      scenario_id: 2,
      name: "Viaduct Variant",
      cost_total: 15000000,
      validation_score: 95,
      validation_status: "PASS",
      length_m: 320,
      lanes: 4,
      width_m: 16,
      max_grade_percent: 2.5,
      geometry_mode: "3d",
      elevation_mode: "terrain",
      warning_count: 0,
      error_count: 0,
    },
  ],
  best_option_by: {
    lowest_cost: 1,
    highest_validation_score: 2,
    fewest_warnings: 2,
  },
  notes: ["Compare assumes identical soil SBC."],
};

describe("ScenarioComparePanel", () => {
  it("renders accessible modal dialog with semantic theme tokens and dismisses on Escape and close click", () => {
    const onClose = vi.fn();

    render(
      <ScenarioComparePanel
        result={RESULT}
        summaries={SUMMARIES}
        onClose={onClose}
      />,
    );

    const dialog = screen.getByRole("dialog", { name: "Scenario comparison" });
    expect(dialog).toHaveAttribute("aria-modal", "true");
    expect(dialog).toHaveClass("bg-card");
    expect(dialog.innerHTML).not.toContain("rgba(11,17,28");
    expect(dialog.innerHTML).not.toContain("#A7F3D0");

    expect(screen.getByText("Compare assumes identical soil SBC.")).toBeInTheDocument();
    expect(screen.getAllByText("Base Alignment").length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText("Viaduct Variant").length).toBeGreaterThanOrEqual(1);

    fireEvent.keyDown(window, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);

    fireEvent.click(
      screen.getByRole("button", { name: "Close scenario comparison" }),
    );
    expect(onClose).toHaveBeenCalledTimes(2);
  });
});
