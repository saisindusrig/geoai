import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import StandardsUpdateBanner from "./StandardsUpdateBanner";
import type { StandardsImpactItemContract } from "@/lib/generated/stage1";

afterEach(cleanup);

const BASE_IMPACTS: StandardsImpactItemContract[] = [
  {
    sourceKey: "is_800",
    standardName: "IS 800 Steel Design",
    pinnedEdition: "2007",
    latestEdition: "2024",
    amendment: "Amd 2",
    jurisdiction: "IN",
    impactStatus: "APPLICABLE_SUPPORTED",
    localAdoptionStatus: "ADOPTED",
    accessRights: "PUBLIC_OPEN",
    offlineFallback: true,
    signoffTransferred: false,
    affectedElementIds: ["col-1", "beam-2", "brace-3"],
    unresolvedQuestion: "Verify offline cache against official portal when online.",
    sourceSha256: "deadbeef",
  },
  {
    sourceKey: "aci_318",
    standardName: "ACI 318 Concrete",
    pinnedEdition: "318-19",
    latestEdition: "318-25",
    amendment: "",
    jurisdiction: "US",
    impactStatus: "APPLICABLE_UNSUPPORTED",
    localAdoptionStatus: "TRANSITION",
    accessRights: "EXPIRED",
    offlineFallback: false,
    signoffTransferred: false,
    affectedElementIds: ["slab-1"],
    unresolvedQuestion: null,
    sourceSha256: null,
  },
];

describe("StandardsUpdateBanner", () => {
  it("renders pinned vs latest edition, local adoption, affected elements, badges, and non-transfer warning", () => {
    const onStage = vi.fn();
    const onDismiss = vi.fn();

    render(
      <StandardsUpdateBanner
        impacts={BASE_IMPACTS}
        onStageUpdate={onStage}
        onDismiss={onDismiss}
      />,
    );

    expect(
      screen.getByRole("region", { name: "Standards and code updates" }),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Existing PE/SE sign-off does not transfer"),
    ).toBeInTheDocument();

    expect(screen.getByText("IS 800 Steel Design")).toBeInTheDocument();
    expect(screen.getByText("2007")).toBeInTheDocument();
    expect(screen.getByText("2024")).toBeInTheDocument();
    expect(screen.getByText("Adopted locally")).toBeInTheDocument();
    expect(screen.getByText("Offline Cache")).toBeInTheDocument();
    expect(screen.getByText(/col-1, beam-2, brace-3/)).toBeInTheDocument();

    expect(screen.getByText("ACI 318 Concrete")).toBeInTheDocument();
    expect(screen.getByText("Transition period")).toBeInTheDocument();
    expect(screen.getByText("Access Expired")).toBeInTheDocument();
    expect(screen.getByText("Unsupported")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Stage Update Draft" }));
    expect(onStage).toHaveBeenCalledWith(BASE_IMPACTS[0]);

    fireEvent.click(
      screen.getByRole("button", { name: "Dismiss standards update banner" }),
    );
    expect(onDismiss).toHaveBeenCalledTimes(1);
  });

  it("renders nothing when dismissed or empty", () => {
    const { container, rerender } = render(
      <StandardsUpdateBanner impacts={[]} />,
    );
    expect(container.firstChild).toBeNull();

    rerender(<StandardsUpdateBanner impacts={BASE_IMPACTS} dismissed />);
    expect(container.firstChild).toBeNull();
  });

  it("renders collapsed compact summary bar when more than 2 impacts are present and expands on toggle", () => {
    const eightImpacts: StandardsImpactItemContract[] = Array.from(
      { length: 8 },
      (_, idx) => ({
        ...BASE_IMPACTS[0],
        sourceKey: `std_${idx}`,
        standardName: `Standard Code ${idx + 1}`,
        jurisdiction: "IN",
        offlineFallback: true,
      }),
    );

    render(<StandardsUpdateBanner impacts={eightImpacts} />);

    const region = screen.getByRole("region", {
      name: "Standards and code updates",
    });
    expect(region).toHaveAttribute("data-expanded", "false");
    expect(
      screen.getByText("Standards & Code Reference Status (8)"),
    ).toBeInTheDocument();
    expect(screen.queryByRole("list")).toBeNull();
    expect(screen.queryByText("Standard Code 1")).toBeNull();

    const toggle = screen.getByTestId("standards-banner-toggle");
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(toggle).toHaveTextContent("Show details (8)");

    fireEvent.click(toggle);
    expect(region).toHaveAttribute("data-expanded", "true");
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByRole("list")).toBeInTheDocument();
    expect(screen.getByText("Standard Code 1")).toBeInTheDocument();
    expect(screen.getByText("Standard Code 8")).toBeInTheDocument();
  });
});
