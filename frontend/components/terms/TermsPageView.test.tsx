import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import TermsPageView from "./TermsPageView";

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
  vi.restoreAllMocks();
});

describe("TermsPageView", () => {
  it("renders unnumbered terms content, no active top-nav highlight, print action, and updated footer", () => {
    const printSpy = vi.spyOn(window, "print").mockImplementation(() => undefined);
    const { container } = render(<TermsPageView />);

    expect(screen.getByRole("heading", { name: "Terms of use" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Public website vs workspace accounts" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Conceptual outputs & licensed verification" })).toBeInTheDocument();
    expect(container.querySelectorAll("img")).toHaveLength(0);

    const desktopNav = within(screen.getByRole("navigation", { name: "Public website navigation" }));
    for (const link of desktopNav.getAllByRole("link")) {
      expect(link).not.toHaveAttribute("aria-current");
    }

    expect(screen.getByRole("link", { name: "public Help Center" })).toHaveAttribute(
      "href",
      "/help-center?article=readiness-statuses",
    );

    fireEvent.click(screen.getByRole("button", { name: /Print or save PDF/i }));
    expect(printSpy).toHaveBeenCalledTimes(1);

    const legal = within(screen.getByRole("navigation", { name: "Legal links" }));
    expect(legal.getByRole("link", { name: "Privacy" })).toHaveAttribute("href", "/privacy");
    expect(legal.getByRole("link", { name: "Terms" })).toHaveAttribute("href", "/terms");
  });
});
