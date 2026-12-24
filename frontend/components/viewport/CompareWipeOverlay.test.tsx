import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import CompareWipeOverlay from "./CompareWipeOverlay";

afterEach(cleanup);

describe("CompareWipeOverlay", () => {
  it("switches across Before, After, Overlay, and Split-Wipe modes", () => {
    const onModeChange = vi.fn();
    const onSplitRatioChange = vi.fn();

    render(
      <CompareWipeOverlay
        mode="before"
        splitRatio={0.5}
        onModeChange={onModeChange}
        onSplitRatioChange={onSplitRatioChange}
      />,
    );

    expect(screen.getByRole("tab", { name: "Before" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(screen.queryByRole("slider")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: "After" }));
    expect(onModeChange).toHaveBeenCalledWith("after");

    fireEvent.click(screen.getByRole("tab", { name: "Overlay" }));
    expect(onModeChange).toHaveBeenCalledWith("overlay");

    fireEvent.click(screen.getByRole("tab", { name: "Split-Wipe" }));
    expect(onModeChange).toHaveBeenCalledWith("split_wipe");
  });

  it("supports keyboard arrow/Home/End and pointer drag on the split slider", () => {
    const onModeChange = vi.fn();
    const onSplitRatioChange = vi.fn();

    const { container } = render(
      <CompareWipeOverlay
        mode="split_wipe"
        splitRatio={0.5}
        onModeChange={onModeChange}
        onSplitRatioChange={onSplitRatioChange}
        beforeLabel="Saved Rev 12"
        afterLabel="Staged Draft"
      />,
    );

    expect(screen.getByText("Saved Rev 12")).toBeInTheDocument();
    expect(screen.getByText("Staged Draft")).toBeInTheDocument();

    const slider = screen.getByRole("slider", {
      name: "Compare split position",
    });
    expect(slider).toHaveAttribute("aria-valuenow", "50");

    fireEvent.keyDown(slider, { key: "ArrowRight" });
    expect(onSplitRatioChange).toHaveBeenCalledWith(0.55);

    fireEvent.keyDown(slider, { key: "ArrowLeft" });
    expect(onSplitRatioChange).toHaveBeenCalledWith(0.45);

    fireEvent.keyDown(slider, { key: "Home" });
    expect(onSplitRatioChange).toHaveBeenCalledWith(0);

    fireEvent.keyDown(slider, { key: "End" });
    expect(onSplitRatioChange).toHaveBeenCalledWith(1);

    // Pointer drag inside bounding rect
    const overlayRoot = container.firstChild as HTMLElement;
    overlayRoot.getBoundingClientRect = () => ({
      left: 0,
      top: 0,
      right: 1000,
      bottom: 500,
      width: 1000,
      height: 500,
      x: 0,
      y: 0,
      toJSON: () => ({}),
    });
    fireEvent.pointerDown(slider, { clientX: 250 });
    expect(onSplitRatioChange).toHaveBeenCalledWith(0.25);
  });
});
