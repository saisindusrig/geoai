import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { PublicSiteHeader, type PublicSiteRoute } from "./PublicSiteHeader";

vi.mock("next/link", () => ({
  default: ({ children, href, onClick, ...props }: React.ComponentProps<"a">) => (
    <a
      href={href}
      onClick={(event) => {
        event.preventDefault();
        onClick?.(event);
      }}
      {...props}
    >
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
  document.body.style.overflow = "";
});

const EXPECTED_NAV_LINKS: { label: string; href: string; route?: PublicSiteRoute }[] = [
  { label: "Home", href: "/" },
  { label: "Walkthrough", href: "/walkthrough", route: "walkthrough" },
  { label: "About", href: "/about", route: "about" },
  { label: "Help", href: "/help-center", route: "help" },
  { label: "Privacy", href: "/privacy", route: "privacy" },
  { label: "Sign in", href: "/login?next=%2Fdashboard" },
  { label: "Launch StruvoCivil", href: "/login?next=%2Fdashboard" },
];

describe("PublicSiteHeader", () => {
  it("renders all 7 nav links in exact order in desktop and mobile navigation", () => {
    render(<PublicSiteHeader active="walkthrough" sectionLabel="Walkthrough" />);

    for (const navName of ["Public website navigation", "Mobile public navigation"]) {
      const nav = within(screen.getByRole("navigation", { name: navName }));
      const links = nav.getAllByRole("link");
      expect(links.map((link) => link.textContent?.trim())).toEqual(
        EXPECTED_NAV_LINKS.map((item) => item.label),
      );
      links.forEach((link, index) => {
        expect(link).toHaveAttribute("href", EXPECTED_NAV_LINKS[index].href);
      });
    }
  });

  it.each<{ active: PublicSiteRoute; sectionLabel: string }>([
    { active: "about", sectionLabel: "About" },
    { active: "help", sectionLabel: "Help Center" },
    { active: "privacy", sectionLabel: "Privacy" },
    { active: "walkthrough", sectionLabel: "Walkthrough" },
  ])("sets aria-current='page' only on the active route ($active)", ({ active, sectionLabel }) => {
    render(<PublicSiteHeader active={active} sectionLabel={sectionLabel} />);

    for (const navName of ["Public website navigation", "Mobile public navigation"]) {
      const nav = within(screen.getByRole("navigation", { name: navName }));
      for (const item of EXPECTED_NAV_LINKS) {
        const link = nav.getByRole("link", { name: item.label });
        if (item.route === active) {
          expect(link).toHaveAttribute("aria-current", "page");
        } else {
          expect(link).not.toHaveAttribute("aria-current");
        }
      }
    }
  });

  it("toggles the mobile drawer, closes on Escape or backdrop click, restores focus, and locks body scroll", () => {
    document.body.style.overflow = "auto";
    render(<PublicSiteHeader active="about" sectionLabel="About" />);

    const toggle = screen.getByRole("button", { name: "Open navigation menu" });
    const mobileMenu = screen.getByRole("navigation", { name: "Mobile public navigation" });

    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(toggle).toHaveAttribute("aria-controls", "sc-pub-mobile-menu");
    expect(mobileMenu).toHaveAttribute("data-open", "false");
    expect(screen.queryByRole("button", { name: "Dismiss navigation menu" })).toBeNull();
    expect(document.body.style.overflow).toBe("auto");

    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(toggle).toHaveAccessibleName("Close navigation menu");
    expect(mobileMenu).toHaveAttribute("data-open", "true");
    expect(document.body.style.overflow).toBe("hidden");

    const backdrop = screen.getByRole("button", { name: "Dismiss navigation menu" });
    expect(backdrop.closest("header")).toBeNull();

    fireEvent.keyDown(window, { key: "Escape" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(toggle).toHaveAccessibleName("Open navigation menu");
    expect(mobileMenu).toHaveAttribute("data-open", "false");
    expect(screen.queryByRole("button", { name: "Dismiss navigation menu" })).toBeNull();
    expect(document.body.style.overflow).toBe("auto");
    expect(toggle).toHaveFocus();

    fireEvent.click(toggle);
    expect(mobileMenu).toHaveAttribute("data-open", "true");
    expect(document.body.style.overflow).toBe("hidden");
    const backdrop2 = screen.getByRole("button", { name: "Dismiss navigation menu" });
    fireEvent.click(backdrop2);
    expect(mobileMenu).toHaveAttribute("data-open", "false");
    expect(document.body.style.overflow).toBe("auto");
    expect(toggle).toHaveFocus();

    fireEvent.click(toggle);
    expect(mobileMenu).toHaveAttribute("data-open", "true");
    const walkthroughLink = within(mobileMenu).getByRole("link", { name: "Walkthrough" });
    walkthroughLink.focus();
    fireEvent.click(walkthroughLink);
    expect(mobileMenu).toHaveAttribute("data-open", "false");
    expect(document.body.style.overflow).toBe("auto");
    expect(walkthroughLink).toHaveFocus();
  });

  it("auto-closes the mobile drawer and restores scroll when viewport expands to desktop", () => {
    let listener: ((event: MediaQueryListEvent) => void) | null = null;
    const originalMatchMedia = window.matchMedia;
    window.matchMedia = vi.fn().mockImplementation((query: string) => ({
      matches: query === "(max-width: 860px)",
      media: query,
      onchange: null,
      addEventListener: (_event: string, cb: (e: MediaQueryListEvent) => void) => {
        listener = cb;
      },
      removeEventListener: () => {
        listener = null;
      },
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    }));

    try {
      render(<PublicSiteHeader active="privacy" sectionLabel="Privacy" />);
      const toggle = screen.getByRole("button", { name: "Open navigation menu" });
      const mobileMenu = screen.getByRole("navigation", { name: "Mobile public navigation" });

      fireEvent.click(toggle);
      expect(mobileMenu).toHaveAttribute("data-open", "true");
      expect(document.body.style.overflow).toBe("hidden");

      act(() => {
        listener?.({ matches: false } as MediaQueryListEvent);
      });
      expect(mobileMenu).toHaveAttribute("data-open", "false");
      expect(document.body.style.overflow).toBe("");
    } finally {
      window.matchMedia = originalMatchMedia;
    }
  });

  it("intercepts Escape in capture phase before an existing bubbling window listener", () => {
    const bubblingHandler = vi.fn();
    window.addEventListener("keydown", bubblingHandler);
    try {
      render(<PublicSiteHeader active="help" sectionLabel="Help Center" />);

      const toggle = screen.getByRole("button", { name: "Open navigation menu" });
      fireEvent.click(toggle);
      expect(toggle).toHaveAttribute("aria-expanded", "true");

      fireEvent.keyDown(window, { key: "Escape" });

      expect(toggle).toHaveAttribute("aria-expanded", "false");
      expect(bubblingHandler).not.toHaveBeenCalled();

      // Once the drawer is closed, Escape reaches the bubbling listener unprevented.
      fireEvent.keyDown(window, { key: "Escape" });
      expect(bubblingHandler).toHaveBeenCalledTimes(1);
      expect(bubblingHandler.mock.calls[0][0].defaultPrevented).toBe(false);
    } finally {
      window.removeEventListener("keydown", bubblingHandler);
    }
  });

  it("renders a clickable button when onSectionClick is provided and a static span otherwise", () => {
    const onSectionClick = vi.fn();
    const { rerender } = render(
      <PublicSiteHeader
        active="help"
        sectionLabel="Help Center"
        onSectionClick={onSectionClick}
      />,
    );

    const sectionButton = screen.getByRole("button", { name: "Help Center" });
    expect(sectionButton).toHaveClass("sc-pub-brand-label");
    fireEvent.click(sectionButton);
    expect(onSectionClick).toHaveBeenCalledTimes(1);

    rerender(<PublicSiteHeader active="about" sectionLabel="About StruvoCivil" />);
    expect(screen.queryByRole("button", { name: "About StruvoCivil" })).toBeNull();
    const staticLabel = screen.getByText("About StruvoCivil");
    expect(staticLabel.tagName).toBe("SPAN");
    expect(staticLabel).toHaveClass("sc-pub-brand-label");
  });

  it("leaves aria-current unset on all nav links when active is omitted or null", () => {
    render(<PublicSiteHeader active={null} sectionLabel="Terms of Use" />);

    for (const navName of ["Public website navigation", "Mobile public navigation"]) {
      const nav = within(screen.getByRole("navigation", { name: navName }));
      for (const link of nav.getAllByRole("link")) {
        expect(link).not.toHaveAttribute("aria-current");
      }
    }
  });
});
