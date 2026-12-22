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
});

describe("PublicHelpCenter", () => {
  it("renders a public no-login overview with featured guides, categories, and FAQs", () => {
    render(<PublicHelpCenter />);
    expect(screen.getByRole("heading", { name: "Hi, how can we help?" })).toBeInTheDocument();
    expect(screen.getByText(/No sign-in required/i)).toBeInTheDocument();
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
  });
});
