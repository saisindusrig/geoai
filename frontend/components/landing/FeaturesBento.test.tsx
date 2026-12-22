import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import FeaturesBento from "./FeaturesBento";

afterEach(() => {
  cleanup();
});

describe("FeaturesBento", () => {
  it("renders the four streamlined feature sections with only the two hero sliders interactive", () => {
    const { container } = render(<FeaturesBento />);
    for (const heading of [
      "Section & X-Ray inspection",
      "Live preliminary BOQ",
      "5-layer structural model",
      "Revisions & exports",
    ]) {
      expect(screen.getByRole("heading", { name: heading })).toBeInTheDocument();
    }

    expect(screen.queryByRole("heading", { name: "AI design assistant" })).toBeNull();
    expect(screen.queryByRole("heading", { name: "Real terrain & survey data" })).toBeNull();
    expect(screen.queryByText("Interactive")).toBeNull();
    expect(screen.queryByText("Illustrative")).toBeNull();
    expect(screen.queryAllByRole("button")).toHaveLength(0);
    expect(container.querySelectorAll('input[type="range"]')).toHaveLength(2);
  });

  it("updates X-Ray cutaway readout and live BOQ quantities", () => {
    render(<FeaturesBento />);
    fireEvent.change(screen.getByRole("slider", { name: "X-Ray cutaway plane" }), {
      target: { value: "74" },
    });
    expect(screen.getByText("CUT 74%")).toBeInTheDocument();

    fireEvent.change(screen.getByRole("slider", { name: "Concept span in meters" }), {
      target: { value: "180" },
    });
    expect(screen.getByText("180 m")).toBeInTheDocument();
    expect(screen.getByText("2,130 m³")).toBeInTheDocument();
  });

  it("shows static layer, revision, and export reference items", () => {
    render(<FeaturesBento />);
    expect(screen.getByText("Envelope & stays")).toBeInTheDocument();
    expect(screen.getByText("PT tendon update")).toBeInTheDocument();
    expect(screen.getByText("IFC4")).toBeInTheDocument();
  });
});
