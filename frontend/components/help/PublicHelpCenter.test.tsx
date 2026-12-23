import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import PublicHelpCenter from "./PublicHelpCenter";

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
  window.history.replaceState(null, "", "/");
});

describe("PublicHelpCenter", () => {
  it("renders a public no-login overview with featured guides, categories, and FAQs", () => {
    const { container } = render(<PublicHelpCenter />);
    expect(screen.getByRole("heading", { name: "Hi, how can we help?" })).toBeInTheDocument();
    expect(screen.getByText(/No sign-in required/i)).toBeInTheDocument();
    expect(
      screen.getByRole("searchbox", { name: "Search Help Center" }),
    ).toHaveAttribute("placeholder", "Search guides or FAQs…");
    expect(container.querySelector(".hc-tags-rail .hc-tag-pill")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "New to StruvoCivil? Start here" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Early ideas vs ready to build" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Getting Started" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Safety, Privacy & Accounts" })).toBeInTheDocument();

    const faqButton = screen.getByRole("button", {
      name: /Do I need to be a civil or structural engineer/i,
    });
    fireEvent.click(faqButton);
    expect(faqButton).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText(/licensed engineer must still review/i)).toBeVisible();
  });

  it("filters articles and FAQs live via search and handles empty states", () => {
    render(<PublicHelpCenter />);
    const input = screen.getByRole("searchbox", { name: "Search Help Center" });
    fireEvent.change(input, { target: { value: "IFC4" } });

    expect(screen.getByRole("heading", { name: /results? for “IFC4”/i })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Export formats for CAD, BIM & reporting" })).toBeInTheDocument();

    fireEvent.change(input, { target: { value: "zzzznonexistentterm" } });
    expect(screen.getByRole("heading", { name: /No results for/i })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Clear search" }));
    expect(screen.getByRole("heading", { name: "Common Topics" })).toBeInTheDocument();
  });

  it("applies quick-topic pills and lets visitors read articles inline without logging in", () => {
    render(<PublicHelpCenter />);
    fireEvent.click(screen.getByRole("button", { name: "Upload a sketch" }));
    expect(screen.getByRole("heading", { name: /Uploading sketches, photos, PDFs/i })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Uploading sketches, photos, PDFs/i }));
    expect(screen.getByRole("heading", { name: /Uploading sketches, photos, PDFs & CAD\/BIM files/i })).toBeInTheDocument();

    const aside = within(screen.getByRole("complementary", { name: "In this category" }));
    expect(aside.getByRole("link", { name: /Open workspace docs/i })).toHaveAttribute(
      "href",
      "/login?next=%2Fhelp",
    );

    fireEvent.click(aside.getByRole("button", { name: /Real-world terrain/i }));
    expect(screen.getByRole("heading", { name: /Real-world terrain & survey data/i })).toBeInTheDocument();

    const breadcrumb = within(screen.getByLabelText("Breadcrumb"));
    fireEvent.click(breadcrumb.getByRole("button", { name: "Help Center" }));
    expect(screen.getByRole("heading", { name: "Common Topics" })).toBeInTheDocument();
  });

  it("opens a category and navigates back cleanly", () => {
    render(<PublicHelpCenter />);
    fireEvent.click(screen.getByRole("button", { name: /Costs, Units & Exports/i }));
    expect(screen.getByRole("heading", { name: "Costs, Units & Exports" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Preliminary BOQ, units & currencies" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "All topics" }));
    expect(screen.getByRole("heading", { name: "Common Topics" })).toBeInTheDocument();

    const company = within(screen.getByRole("navigation", { name: "Company links" }));
    expect(company.getByRole("link", { name: "About" })).toHaveAttribute("href", "/about");
    const resources = within(screen.getByRole("navigation", { name: "Resources links" }));
    expect(resources.getByRole("link", { name: "Help Center" })).toHaveAttribute("href", "/help-center");
    const legal = within(screen.getByRole("navigation", { name: "Legal links" }));
    expect(legal.getByRole("link", { name: "Privacy" })).toHaveAttribute("href", "/privacy");
    expect(legal.getByRole("link", { name: "Terms" })).toHaveAttribute("href", "/terms");
    expect(screen.getByText(/licensed professional verification before construction/i)).toBeInTheDocument();
  });

  it("reads ?article= and ?category= query params on mount and links to /walkthrough", () => {
    window.history.replaceState(null, "", "/help-center?article=readiness-statuses");
    const view = render(<PublicHelpCenter />);

    const desktopNav = within(screen.getByRole("navigation", { name: "Public website navigation" }));
    expect(desktopNav.getByRole("link", { name: "Help" })).toHaveAttribute("aria-current", "page");
    expect(
      screen.getByRole("link", { name: /Watch product walkthrough/i }),
    ).toHaveAttribute("href", "/walkthrough");

    expect(
      screen.getByRole("heading", { name: "What readiness statuses mean (Early Idea to Approved)" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("complementary", { name: "In this category" }),
    ).toBeInTheDocument();

    view.unmount();
    window.history.replaceState(null, "", "/help-center?category=costs-units-exports");
    render(<PublicHelpCenter />);

    expect(screen.getByRole("heading", { name: "Costs, Units & Exports" })).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Preliminary BOQ, units & currencies" }),
    ).toBeInTheDocument();
  });

  it("restores state on popstate, announces search counts in aria-live region, and handles Escape navigation", () => {
    window.history.replaceState(null, "", "/help-center");
    render(<PublicHelpCenter />);

    const liveStatus = screen.getByRole("status");
    expect(liveStatus).toHaveAttribute("aria-live", "polite");
    expect(liveStatus.textContent).toBe("");

    // Search updates aria-live status
    const input = screen.getByRole("searchbox", { name: "Search Help Center" });
    fireEvent.change(input, { target: { value: "IFC4" } });
    expect(liveStatus.textContent).toMatch(/\d+ results? for IFC4/i);

    fireEvent.change(input, { target: { value: "zzzznonexistentterm" } });
    expect(liveStatus.textContent).toBe("No results for zzzznonexistentterm");

    // Escape clears active search
    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.getByRole("heading", { name: "Common Topics" })).toBeInTheDocument();
    expect(liveStatus.textContent).toBe("");

    // Navigate into category -> article
    fireEvent.click(screen.getByRole("button", { name: /Costs, Units & Exports/i }));
    expect(window.location.search).toBe("?category=costs-units-exports");
    fireEvent.click(
      screen.getByRole("button", { name: /Preliminary BOQ, units & currencies/i }),
    );
    expect(window.location.search).toBe("?article=boq-units-and-currencies");

    // If Escape is handled by the open mobile drawer in capture phase, PublicHelpCenter stays on the article
    const toggle = screen.getByRole("button", { name: "Open navigation menu" });
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    fireEvent.keyDown(window, { key: "Escape" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(
      screen.getByRole("heading", { level: 1, name: "Preliminary BOQ, units & currencies" }),
    ).toBeInTheDocument();
    expect(window.location.search).toBe("?article=boq-units-and-currencies");

    // Unprevented Escape steps back from article -> category -> overview
    fireEvent.keyDown(window, { key: "Escape" });
    expect(
      screen.getByRole("heading", { level: 2, name: "Costs, Units & Exports" }),
    ).toBeInTheDocument();
    expect(window.location.search).toBe("?category=costs-units-exports");
    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.getByRole("heading", { level: 2, name: "Common Topics" })).toBeInTheDocument();
    expect(window.location.search).toBe("");

    // popstate restores ?article= and clears active search query
    fireEvent.change(input, { target: { value: "terrain" } });
    expect(screen.getByRole("heading", { name: /results? for “terrain”/i })).toBeInTheDocument();
    window.history.replaceState(null, "", "/help-center?article=readiness-statuses");
    fireEvent(window, new PopStateEvent("popstate"));
    expect(
      screen.getByRole("heading", {
        level: 1,
        name: "What readiness statuses mean (Early Idea to Approved)",
      }),
    ).toBeInTheDocument();
    expect(input).toHaveValue("");

    // popstate back to root restores overview
    window.history.replaceState(null, "", "/help-center");
    fireEvent(window, new PopStateEvent("popstate"));
    expect(screen.getByRole("heading", { level: 2, name: "Common Topics" })).toBeInTheDocument();
    expect(window.location.search).toBe("");
  });

  it("closes the mobile drawer on first Escape without clearing active search, then clears search on second Escape", () => {
    window.history.replaceState(null, "", "/help-center");
    render(<PublicHelpCenter />);

    const input = screen.getByRole("searchbox", { name: "Search Help Center" });
    fireEvent.change(input, { target: { value: "terrain" } });
    expect(input).toHaveValue("terrain");
    expect(screen.getByRole("heading", { level: 2, name: /results? for “terrain”/i })).toBeInTheDocument();

    const toggle = screen.getByRole("button", { name: "Open navigation menu" });
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");

    // First Escape closes the mobile drawer only; search state stays intact
    fireEvent.keyDown(window, { key: "Escape" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(input).toHaveValue("terrain");
    expect(screen.getByRole("heading", { level: 2, name: /results? for “terrain”/i })).toBeInTheDocument();

    // Second Escape clears search back to overview
    fireEvent.keyDown(window, { key: "Escape" });
    expect(input).toHaveValue("");
    expect(screen.getByRole("heading", { level: 2, name: "Common Topics" })).toBeInTheDocument();
    expect(window.location.search).toBe("");
  });
});
