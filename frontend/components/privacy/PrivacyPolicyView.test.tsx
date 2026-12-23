import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import PrivacyPolicyView from "./PrivacyPolicyView";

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

describe("PrivacyPolicyView", () => {
  it("renders the redesigned public privacy page with all 6 numbered sections and shared footer", () => {
    const { container } = render(<PrivacyPolicyView />);
    expect(screen.getByRole("heading", { name: "Privacy & data use" })).toBeInTheDocument();
    expect(screen.getByText(/No sign-in required/i, { selector: ".privacy-badge" })).toBeInTheDocument();
    expect(
      screen.getByText(
        "The homepage, Walkthrough, About page, Privacy page, and public Help Center are open to every visitor with no account required.",
      ),
    ).toBeInTheDocument();
    const tableHint = container.querySelector(".privacy-table-hint");
    expect(tableHint).toBeInTheDocument();
    expect(tableHint).toHaveTextContent("Swipe horizontally to view all columns");
    expect(tableHint?.nextElementSibling).toHaveClass("privacy-table-wrap");

    const toc = within(screen.getByRole("navigation", { name: "Privacy sections" }));
    expect(toc.getByRole("link", { name: /Information we process/i })).toHaveAttribute("href", "#information");
    expect(toc.getByRole("link", { name: /Account & data requests/i })).toHaveAttribute("href", "#data-requests");

    expect(screen.getByRole("heading", { name: "Information StruvoCivil processes" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Public pages vs signed-in workspace" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Third-party map and AI services" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Sessions & browser storage" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Engineering safety & readiness notice" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Account & project-data requests" })).toBeInTheDocument();

    const resources = within(screen.getByRole("navigation", { name: "Resources links" }));
    expect(resources.getByRole("link", { name: "Help Center" })).toHaveAttribute("href", "/help-center");
    const legal = within(screen.getByRole("navigation", { name: "Legal links" }));
    expect(legal.getByRole("link", { name: "Privacy" })).toHaveAttribute("href", "/privacy");
    expect(legal.getByRole("link", { name: "Terms" })).toHaveAttribute("href", "/terms");
  });

  it("supports TOC active state, mobile menu toggle, and print button", () => {
    const printSpy = vi.spyOn(window, "print").mockImplementation(() => undefined);
    render(<PrivacyPolicyView />);

    const toc = within(screen.getByRole("navigation", { name: "Privacy sections" }));
    const storageLink = toc.getByRole("link", { name: /Sessions & browser storage/i });
    fireEvent.click(storageLink);
    expect(storageLink).toHaveAttribute("data-active", "true");

    fireEvent.click(screen.getByRole("button", { name: /Print or save PDF/i }));
    expect(printSpy).toHaveBeenCalledTimes(1);

    const toggle = screen.getByRole("button", { name: "Open navigation menu" });
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
  });

  it("sets aria-current on Privacy, deep-links readiness to Help Center, links TOC to /walkthrough, and activates section 06 at bottom scroll", () => {
    const { container } = render(<PrivacyPolicyView />);

    const desktopNav = within(screen.getByRole("navigation", { name: "Public website navigation" }));
    expect(desktopNav.getByRole("link", { name: "Privacy" })).toHaveAttribute("aria-current", "page");

    expect(screen.getByRole("link", { name: "public Help Center" })).toHaveAttribute(
      "href",
      "/help-center?article=readiness-statuses",
    );

    const tocAside = within(screen.getByRole("complementary", { name: "On this page" }));
    expect(tocAside.getByRole("link", { name: /Product walkthrough/i })).toHaveAttribute(
      "href",
      "/walkthrough",
    );

    const scrollContainer = container.querySelector(".sc-pub-page.privacy-page") as HTMLDivElement;
    Object.defineProperty(scrollContainer, "scrollHeight", { value: 2000, configurable: true });
    Object.defineProperty(scrollContainer, "clientHeight", { value: 800, configurable: true });
    Object.defineProperty(scrollContainer, "scrollTop", {
      value: 1185,
      configurable: true,
      writable: true,
    });

    fireEvent.scroll(scrollContainer);

    const toc = within(screen.getByRole("navigation", { name: "Privacy sections" }));
    expect(toc.getByRole("link", { name: /Account & data requests/i })).toHaveAttribute(
      "data-active",
      "true",
    );
  });
});
