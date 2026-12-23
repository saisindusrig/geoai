import { cleanup, fireEvent, render, screen, act } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import HowItWorksFlow from "./HowItWorksFlow";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("HowItWorksFlow", () => {
  it("renders all three stations without eyebrow pills, badge labels, or prev/next arrows", () => {
    render(<HowItWorksFlow reduced />);
    const step1 = screen.getByRole("button", { name: "Step 1: Pick your site" });
    const step2 = screen.getByRole("button", { name: "Step 2: Generate a concept" });
    const step3 = screen.getByRole("button", { name: "Step 3: Inspect, estimate & export" });

    expect(screen.queryByText("CONCEPT PREVIEW")).toBeNull();
    expect(screen.queryByRole("button", { name: "Previous step" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Next step" })).toBeNull();

    expect(step1).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByText("EL +142.8 m")).toBeInTheDocument();

    fireEvent.click(step2);
    expect(step2).toHaveAttribute("aria-pressed", "true");
    expect(step1).toHaveAttribute("aria-pressed", "false");
    expect(screen.getByText("SPAN · 180 m")).toBeInTheDocument();

    fireEvent.click(step3);
    expect(step3).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByText("LIVE BOQ · SYNCED")).toBeInTheDocument();
    expect(screen.getByText("IFC4")).toBeInTheDocument();
  });

  it("supports keyboard arrow, Home, and End navigation across station nodes", () => {
    render(<HowItWorksFlow reduced />);
    const step1 = screen.getByRole("button", { name: "Step 1: Pick your site" });
    const step2 = screen.getByRole("button", { name: "Step 2: Generate a concept" });
    const step3 = screen.getByRole("button", { name: "Step 3: Inspect, estimate & export" });

    fireEvent.keyDown(step1, { key: "ArrowRight" });
    expect(step2).toHaveFocus();
    expect(step2).toHaveAttribute("aria-pressed", "true");

    fireEvent.keyDown(step2, { key: "End" });
    expect(step3).toHaveFocus();
    expect(step3).toHaveAttribute("aria-pressed", "true");

    fireEvent.keyDown(step3, { key: "Home" });
    expect(step1).toHaveFocus();
    expect(step1).toHaveAttribute("aria-pressed", "true");
  });

  it("switches preview via dot tabs and respects reduced motion (no autoplay)", () => {
    vi.useFakeTimers();
    render(<HowItWorksFlow reduced />);
    act(() => {
      vi.advanceTimersByTime(12000);
    });
    expect(screen.getByRole("button", { name: "Step 1: Pick your site" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );

    fireEvent.click(screen.getByRole("tab", { name: "Show Generate a concept" }));
    expect(screen.getByRole("button", { name: "Step 2: Generate a concept" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
  });

  it("auto-advances when visible and pauses once the user interacts", () => {
    vi.useFakeTimers();
    render(<HowItWorksFlow />);
    act(() => {
      vi.advanceTimersByTime(5600);
    });
    expect(screen.getByRole("button", { name: "Step 2: Generate a concept" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );

    fireEvent.click(screen.getByRole("button", { name: "Step 1: Pick your site" }));
    act(() => {
      vi.advanceTimersByTime(12000);
    });
    expect(screen.getByRole("button", { name: "Step 1: Pick your site" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
  });

  it("supports scroll-driven controlled steps without autoplay fighting scroll", () => {
    vi.useFakeTimers();
    const onStepSelect = vi.fn();
    const view = render(<HowItWorksFlow scrollDriven activeStep={1} onStepSelect={onStepSelect} />);
    expect(screen.getByRole("button", { name: "Step 2: Generate a concept" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );

    act(() => {
      vi.advanceTimersByTime(12000);
    });
    expect(onStepSelect).not.toHaveBeenCalled();

    view.rerender(<HowItWorksFlow scrollDriven activeStep={2} onStepSelect={onStepSelect} />);
    expect(screen.getByRole("button", { name: "Step 3: Inspect, estimate & export" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );

    fireEvent.click(screen.getByRole("button", { name: "Step 1: Pick your site" }));
    expect(onStepSelect).toHaveBeenCalledWith(0);
  });
});
