import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import ContactPageView from "./ContactPageView";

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
  vi.unstubAllEnvs();
  vi.restoreAllMocks();
});

describe("ContactPageView", () => {
  it("shows deployment-administrator guidance when NEXT_PUBLIC_CONTACT_EMAIL is unset", () => {
    vi.stubEnv("NEXT_PUBLIC_CONTACT_EMAIL", "");
    render(<ContactPageView />);

    expect(screen.getByRole("heading", { name: "Contact StruvoCivil" })).toBeInTheDocument();
    expect(screen.getByText(/No public email address is configured/i)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Send email/i })).toBeNull();

    const desktopNav = within(screen.getByRole("navigation", { name: "Public website navigation" }));
    for (const link of desktopNav.getAllByRole("link")) {
      expect(link).not.toHaveAttribute("aria-current");
    }
  });

  it("renders configured email with mailto link and working copy button", async () => {
    vi.stubEnv("NEXT_PUBLIC_CONTACT_EMAIL", "team@example.org");
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText },
      configurable: true,
    });

    render(<ContactPageView />);

    expect(screen.getByText("team@example.org")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Send email/i })).toHaveAttribute(
      "href",
      "mailto:team@example.org",
    );

    fireEvent.click(screen.getByRole("button", { name: /Copy email/i }));
    await waitFor(() => {
      expect(writeText).toHaveBeenCalledWith("team@example.org");
    });
    expect(screen.getByRole("button", { name: /Copied/i })).toBeInTheDocument();
  });
});
