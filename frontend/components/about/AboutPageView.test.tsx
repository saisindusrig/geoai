import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import AboutPageView from "./AboutPageView";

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

describe("AboutPageView", () => {
  it("renders the minimal about page with 4 disciplines, workflow, exports, and shared footer", () => {
    render(<AboutPageView />);
    expect(
      screen.getByRole("heading", { name: "Built for real-world civil and structural engineering." }),
    ).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Architecture" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Structural" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "MEPF" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Civil & Infra" })).toBeInTheDocument();
    expect(screen.getByText(/Plan → Design → Analyze → Review → Deliver/)).toBeInTheDocument();
    expect(screen.getByText(/GLB · PDF · CSV · GeoJSON · STEP · IFC4/)).toBeInTheDocument();

    const resources = within(screen.getByRole("navigation", { name: "Resources links" }));
    expect(resources.getByRole("link", { name: "Help Center" })).toHaveAttribute("href", "/help-center");
    const legal = within(screen.getByRole("navigation", { name: "Legal links" }));
    expect(legal.getByRole("link", { name: "Privacy" })).toHaveAttribute("href", "/privacy");
    expect(legal.getByRole("link", { name: "Terms" })).toHaveAttribute("href", "/terms");
  });

  it("toggles mobile navigation cleanly", () => {
    render(<AboutPageView />);
    const toggle = screen.getByRole("button", { name: "Open navigation menu" });
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
  });

  it("highlights About in the shared header, keeps minimal content, and links quietly to /walkthrough", () => {
    const { container } = render(<AboutPageView />);
    const desktopNav = within(screen.getByRole("navigation", { name: "Public website navigation" }));
    expect(desktopNav.getByRole("link", { name: "About" })).toHaveAttribute("aria-current", "page");

    expect(
      screen.getByRole("link", { name: /Watch product walkthrough/i }),
    ).toHaveAttribute("href", "/walkthrough");

    expect(container.querySelectorAll("img")).toHaveLength(0);
    expect(container.querySelectorAll(".stat-card, .about-stat, .about-stats")).toHaveLength(0);
  });
});
