import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import SecurityPageView from "./SecurityPageView";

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

describe("SecurityPageView", () => {
  it("renders factual safeguards, readiness ladder without numbering, and cross-links", () => {
    const printSpy = vi.spyOn(window, "print").mockImplementation(() => undefined);
    const { container } = render(<SecurityPageView />);

    expect(screen.getByRole("heading", { name: "Security & trust" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Access & session isolation" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Validated file ingestion" })).toBeInTheDocument();
    expect(
      within(screen.getByLabelText("Readiness states")).getByText("Engineer Approved"),
    ).toBeInTheDocument();
    expect(screen.queryByText(/Stage \d/i)).toBeNull();
    expect(container.querySelectorAll("img")).toHaveLength(0);

    const desktopNav = within(screen.getByRole("navigation", { name: "Public website navigation" }));
    for (const link of desktopNav.getAllByRole("link")) {
      expect(link).not.toHaveAttribute("aria-current");
    }

    fireEvent.click(screen.getByRole("button", { name: /Print or save PDF/i }));
    expect(printSpy).toHaveBeenCalledTimes(1);

    expect(screen.getByRole("link", { name: "Contact page" })).toHaveAttribute("href", "/contact");
    expect(screen.getByRole("link", { name: "Privacy Policy" })).toHaveAttribute("href", "/privacy");
    expect(screen.getByRole("link", { name: "Terms of Use" })).toHaveAttribute("href", "/terms");
  });
});
