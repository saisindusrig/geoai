import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import AlternativesComparisonMatrix, {
  type RejectedTradeoffOption,
  type TradeoffAlternativeOption,
} from "./AlternativesComparisonMatrix";

afterEach(cleanup);

const OPTIONS: TradeoffAlternativeOption[] = [
  {
    id: "opt_cost",
    title: "Precast I-Girder Span",
    archetype: "bridge_i_girder",
    foundationType: "pile_group",
    siteFitScore: 82,
    keySpec: "4 spans × 30m",
    tradeoffNote: "Lowest direct capital cost.",
    recommended: false,
    costCrInr: null,
    costMUsd: null,
    costStatus: "PARTIAL_EXCLUSIONS",
    unpricedItemCodes: ["BEARINGS_PTFE", "EXPANSION_JOINT"],
    durationMonths: 11.0,
    headingCategory: "lowest_cost",
    evidencedMeasures: [
      {
        axis: "environment",
        label: "Embodied Carbon",
        value: 412.5,
        unit: "tCO2e",
        status: "EVIDENCED",
        evidenceSource: "ICE v3.0 BOQ",
      },
    ],
  },
  {
    id: "opt_cap",
    title: "Twin-Cell Box Girder",
    archetype: "bridge_box_girder",
    foundationType: "pile_group",
    siteFitScore: 94,
    keySpec: "3 spans × 40m",
    tradeoffNote: "Higher clear-aisle and torsional capacity.",
    recommended: true,
    costCrInr: 18.4,
    costMUsd: 2.21,
    costStatus: "PRICED",
    durationMonths: 12.5,
    headingCategory: "greater_capacity",
    evidencedMeasures: [
      {
        axis: "space",
        label: "Clear Under-Deck Width",
        value: 14.2,
        unit: "m",
        status: "EVIDENCED",
        evidenceSource: "Site envelope",
      },
    ],
  },
  {
    id: "opt_easy",
    title: "Modular Steel Composite",
    archetype: "bridge_composite",
    foundationType: "pad_footing",
    siteFitScore: 86,
    keySpec: "4 spans × 30m",
    tradeoffNote: "Rapid off-site fabrication.",
    recommended: false,
    costCrInr: null,
    costMUsd: null,
    costStatus: "UNKNOWN",
    durationMonths: 8.5,
    headingCategory: "easier_construction",
    evidencedMeasures: [
      {
        axis: "time",
        label: "Erection Duration",
        value: 8.5,
        unit: "months",
        status: "EVIDENCED",
        evidenceSource: "Construction schedule",
      },
    ],
  },
];

const REJECTED: RejectedTradeoffOption[] = [
  {
    id: "opt_blocked",
    title: "Central Pier Low-Cost Frame",
    violatedConstraints: ["min_aisle_width_m >= 6.0 m"],
    rejectedReason: "Intermediate column encroaches into the 6.0 m loading aisle.",
  },
];

describe("AlternativesComparisonMatrix", () => {
  it("renders the 3 core headings, evidenced measures, nullable cost formatting, and rejected options", () => {
    const onSelect = vi.fn();

    render(
      <AlternativesComparisonMatrix
        options={OPTIONS}
        rejectedOptions={REJECTED}
        baselineLabel="Current Saved Baseline"
        onSelectOption={onSelect}
      />,
    );

    expect(
      screen.getByRole("heading", { name: "Lower Cost" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Greater Capacity" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Easier Construction" }),
    ).toBeInTheDocument();

    // Nullable cost formatting (never fabricated zero)
    expect(
      screen.getByText("Cost incomplete (Partial exclusions)"),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/BEARINGS_PTFE, EXPANSION_JOINT/),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Cost unknown (unpriced rates)"),
    ).toBeInTheDocument();
    expect(screen.getByText("₹18.40 Cr · $2.21M")).toBeInTheDocument();

    // Evidenced measures
    expect(screen.getByText(/Embodied Carbon/)).toBeInTheDocument();
    expect(screen.getByText("412.5 tCO2e")).toBeInTheDocument();
    expect(screen.getByText(/Clear Under-Deck Width/)).toBeInTheDocument();
    expect(screen.getByText(/Erection Duration/)).toBeInTheDocument();

    // Rejected options
    expect(screen.getByText("Central Pier Low-Cost Frame")).toBeInTheDocument();
    expect(
      screen.getByText(/Intermediate column encroaches into the 6.0 m loading aisle/),
    ).toBeInTheDocument();

    fireEvent.click(
      screen.getAllByRole("button", { name: "Stage Option in Preview" })[1],
    );
    expect(onSelect).toHaveBeenCalledWith(OPTIONS[1]);
  });

  it("renders the noOptionImprovesBaseline banner when true", () => {
    render(
      <AlternativesComparisonMatrix
        options={[]}
        noOptionImprovesBaseline
      />,
    );

    expect(
      screen.getByText("No option improves on current baseline"),
    ).toBeInTheDocument();
  });
});
