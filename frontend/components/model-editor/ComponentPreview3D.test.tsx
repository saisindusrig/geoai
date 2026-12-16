import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ComponentPreview3D } from "./ComponentPreview3D";
import { buildHardwareComponent } from "@/lib/hardware-catalog";
import { buildStructuralComponent } from "@/lib/structural-catalog";

describe("ComponentPreview3D Interactive CAD Inspector", () => {
  it("renders ISO fastener stress metrics and toggles the display mesh independently of the BIM level of development", () => {
    const bolt = buildHardwareComponent({
      catalogId: "hw.bolt.hsfg_hex",
      componentId: "preview-bolt",
      variantId: "M20x70-10.9",
    });
    render(<ComponentPreview3D component={bolt} />);

    expect(screen.getByLabelText("Live 3D Precision Component Inspector")).toBeInTheDocument();
    expect(screen.getByText("hex_bolt")).toBeInTheDocument();
    expect(screen.getByText("2.5 mm")).toBeInTheDocument();
    expect(screen.getByText(/mm2/)).toBeInTheDocument();

    const lodBtn = screen.getByRole("button", { name: "Detailed" });
    fireEvent.click(lodBtn);
    expect(screen.getByRole("button", { name: "Lightweight" })).toBeInTheDocument();
  });

  it("renders disambiguated castellated beam section properties A, Iy, J", () => {
    const cellBeam = buildStructuralComponent({
      catalogId: "str_steel_peb_tapered",
      componentId: "preview-cell",
      variantId: "CELLULAR-520",
    });
    render(<ComponentPreview3D component={cellBeam} />);

    expect(screen.getByText("castellated_beam")).toBeInTheDocument();
    expect(screen.getByText(/Iy:/)).toBeInTheDocument();
    expect(screen.getByText(/J:/)).toBeInTheDocument();
  });
});
