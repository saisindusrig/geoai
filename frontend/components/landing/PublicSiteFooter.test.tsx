import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import PublicSiteFooter from "./PublicSiteFooter";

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

describe("PublicSiteFooter", () => {
  it("renders brand, 3 balanced columns without Systems, legal bar, and engineering disclaimer", () => {
    render(<PublicSiteFooter />);
    expect(screen.getByText(/Architecture · Structural · MEPF · Civil & Infra/i)).toBeInTheDocument();

    const product = within(screen.getByRole("navigation", { name: "Footer navigation" }));
    expect(product.getByRole("link", { name: "Formats & Standards" })).toHaveAttribute("href", "/formats");
    expect(product.getByRole("link", { name: "Release Notes" })).toHaveAttribute("href", "/changelog");

    expect(screen.queryByRole("navigation", { name: "Infrastructure systems" })).toBeNull();

    const resources = within(screen.getByRole("navigation", { name: "Resources links" }));
    expect(resources.getByRole("link", { name: "Walkthrough" })).toHaveAttribute("href", "/walkthrough");
    expect(resources.getByRole("link", { name: "Help Center" })).toHaveAttribute("href", "/help-center");
    expect(resources.getByRole("link", { name: "FAQ" })).toHaveAttribute("href", "/#faq");
    expect(resources.getByRole("link", { name: "Contact" })).toHaveAttribute("href", "/contact");

    const company = within(screen.getByRole("navigation", { name: "Company links" }));
    expect(company.getByRole("link", { name: "About" })).toHaveAttribute("href", "/about");
    expect(company.getByRole("link", { name: "Security" })).toHaveAttribute("href", "/security");
    expect(company.getByRole("link", { name: "Launch StruvoCivil" })).toHaveAttribute(
      "href",
      "/login?next=%2Fdashboard",
    );
    expect(company.getByRole("link", { name: "Sign in" })).toHaveAttribute(
      "href",
      "/login?next=%2Fdashboard",
    );

    const legal = within(screen.getByRole("navigation", { name: "Legal links" }));
    expect(legal.getByRole("link", { name: "Privacy" })).toHaveAttribute("href", "/privacy");
    expect(legal.getByRole("link", { name: "Terms" })).toHaveAttribute("href", "/terms");
    expect(screen.getByText(/licensed professional verification before construction/i)).toBeInTheDocument();
  });

  it("prefixes section links for subpages", () => {
    render(<PublicSiteFooter />);
    const product = within(screen.getByRole("navigation", { name: "Footer navigation" }));
    expect(product.getByRole("link", { name: "Features" })).toHaveAttribute("href", "/#features");
    expect(product.getByRole("link", { name: "Layer walkthrough" })).toHaveAttribute(
      "href",
      "/#intelligence",
    );

    const resources = within(screen.getByRole("navigation", { name: "Resources links" }));
    expect(resources.getByRole("link", { name: "Walkthrough" })).toHaveAttribute("href", "/walkthrough");
    expect(resources.getByRole("link", { name: "FAQ" })).toHaveAttribute("href", "/#faq");
  });

  it("calls in-page callbacks on the homepage", () => {
    const onWalkthrough = vi.fn();
    const onBackToTop = vi.fn();

    render(
      <PublicSiteFooter
        isHome
        onWalkthrough={onWalkthrough}
        onBackToTop={onBackToTop}
      />,
    );

    const resources = within(screen.getByRole("navigation", { name: "Resources links" }));
    fireEvent.click(resources.getByRole("button", { name: "Walkthrough" }));
    expect(onWalkthrough).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole("link", { name: "Back to StruvoCivil home" }));
    expect(onBackToTop).toHaveBeenCalledTimes(1);
  });

  it("preserves the width prop on the footer element", () => {
    const { rerender } = render(<PublicSiteFooter isHome />);
    expect(screen.getByRole("contentinfo")).toHaveAttribute("data-width", "full");

    rerender(<PublicSiteFooter width="site" />);
    expect(screen.getByRole("contentinfo")).toHaveAttribute("data-width", "site");
  });
});
