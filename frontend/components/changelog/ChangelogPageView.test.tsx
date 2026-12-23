import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import ChangelogPageView from "./ChangelogPageView";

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

describe("ChangelogPageView", () => {
  it("renders factual shipped capability groups without fabricated dates or version numbers", () => {
    render(<ChangelogPageView />);

    expect(screen.getByRole("heading", { name: "Release notes" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Pre-login website & visitor guides" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Real-terrain systems & inspection" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Multi-format inputs & coordinated exports" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Verification & readiness safeguards" })).toBeInTheDocument();
    expect(screen.queryByText(/\bv\d+\.\d+\.\d+\b/)).toBeNull();

    const desktopNav = within(screen.getByRole("navigation", { name: "Public website navigation" }));
    for (const link of desktopNav.getAllByRole("link")) {
      expect(link).not.toHaveAttribute("aria-current");
    }

    const resources = within(screen.getByRole("navigation", { name: "Resources links" }));
    expect(resources.getByRole("link", { name: "Contact" })).toHaveAttribute("href", "/contact");
  });
});
