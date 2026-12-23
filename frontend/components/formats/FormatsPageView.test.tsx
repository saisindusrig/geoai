import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import FormatsPageView from "./FormatsPageView";

vi.mock("next/link", () => ({
  default: ({ children, href, ...props }: React.ComponentProps<"a">) => (
    <a href={href} {...props}>
      {children}
    </a>
  ),
}));

vi.mock("@/lib/auth-routes", () => ({
  appEntryPath: (path: string) => `/login?next=${encodeURIComponent(path)}`,
  loginPath: (path: string) => `/login?next=${encodeURIComponent(path)}`,
}));

afterEach(() => {
  cleanup();
});

describe("FormatsPageView", () => {
  it("lists all 6 export formats, input hygiene categories, and coverage labels", () => {
    const { container } = render(<FormatsPageView />);

    expect(screen.getByRole("heading", { name: "Formats & standards" })).toBeInTheDocument();
    for (const fmt of ["GLB", "PDF", "CSV", "GeoJSON", "STEP", "IFC4"]) {
      expect(screen.getByRole("cell", { name: fmt })).toBeInTheDocument();
    }

    expect(screen.getByText(/GEOMETRY_REFERENCE_ONLY/)).toBeInTheDocument();
    expect(screen.getByText("Supported")).toBeInTheDocument();
    expect(screen.getByText("Partial")).toBeInTheDocument();
    expect(screen.getByText("Unsupported")).toBeInTheDocument();
    expect(container.querySelector(".sc-doc-table-hint")).toBeInTheDocument();

    const desktopNav = within(screen.getByRole("navigation", { name: "Public website navigation" }));
    for (const link of desktopNav.getAllByRole("link")) {
      expect(link).not.toHaveAttribute("aria-current");
    }
  });
});
