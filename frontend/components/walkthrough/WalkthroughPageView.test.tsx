import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import WalkthroughPageView from "./WalkthroughPageView";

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
});

describe("WalkthroughPageView", () => {
  it("renders the theater video with poster, shared header active state, and shared footer", () => {
    render(<WalkthroughPageView />);

    expect(
      screen.getByRole("heading", { name: "See StruvoCivil from site to export." }),
    ).toBeInTheDocument();

    const video = screen.getByLabelText("StruvoCivil product walkthrough video");
    expect(video.tagName).toBe("VIDEO");
    expect(video).toHaveAttribute("src", "/media/struvocivil-walkthrough.webm");
    expect(video).toHaveAttribute("poster", "/media/walkthrough-poster.png");
    expect(video).toHaveAttribute("controls");

    const desktopNav = within(screen.getByRole("navigation", { name: "Public website navigation" }));
    expect(desktopNav.getByRole("link", { name: "Walkthrough" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(desktopNav.getByRole("link", { name: "About" })).not.toHaveAttribute("aria-current");

    const company = within(screen.getByRole("navigation", { name: "Company links" }));
    expect(company.getByRole("link", { name: "About" })).toHaveAttribute("href", "/about");
    expect(company.getByRole("link", { name: "Security" })).toHaveAttribute("href", "/security");
    const resources = within(screen.getByRole("navigation", { name: "Resources links" }));
    expect(resources.getByRole("link", { name: "Help Center" })).toHaveAttribute("href", "/help-center");
    const legal = within(screen.getByRole("navigation", { name: "Legal links" }));
    expect(legal.getByRole("link", { name: "Privacy" })).toHaveAttribute("href", "/privacy");
    expect(legal.getByRole("link", { name: "Terms" })).toHaveAttribute("href", "/terms");
  });

  it("switches all 4 chapter tabs via click and keyboard navigation with expected crop modes", () => {
    const { container } = render(<WalkthroughPageView />);

    const tablist = screen.getByRole("tablist", { name: "Walkthrough chapters" });
    const tabs = within(tablist).getAllByRole("tab");
    expect(tabs).toHaveLength(4);

    const expectedChapters = [
      {
        tabName: /Site & real terrain/i,
        title: "Site & real terrain",
        crop: "viewport",
        src: "/media/walkthrough-poster.png",
        helpHref: "/help-center?article=terrain-and-survey-data",
      },
      {
        tabName: /3D model workspace/i,
        title: "3D model workspace",
        crop: "viewport",
        src: "/media/workspace-3d.png",
        helpHref: "/help-center?article=all-four-disciplines",
      },
      {
        tabName: /Section & X-Ray inspection/i,
        title: "Section & X-Ray inspection",
        crop: "viewport",
        src: "/media/xray-cutaway.png",
        helpHref: "/help-center?article=layers-section-and-xray",
      },
      {
        tabName: /Live preliminary BOQ/i,
        title: "Live preliminary BOQ",
        crop: "full",
        src: "/media/boq-estimate.png",
        helpHref: "/help-center?article=boq-units-and-currencies",
      },
    ];

    expectedChapters.forEach((chapter, index) => {
      fireEvent.click(tabs[index]);
      expect(tabs[index]).toHaveAttribute("aria-selected", "true");
      const panel = screen.getByRole("tabpanel");
      expect(within(panel).getByRole("heading", { name: chapter.title })).toBeInTheDocument();
      expect(within(panel).getByRole("link", { name: /Read guide in Help Center/i })).toHaveAttribute(
        "href",
        chapter.helpHref,
      );
      const media = container.querySelector(".wt-chapter-media");
      expect(media).toHaveAttribute("data-crop", chapter.crop);
      expect(media?.querySelector("img")).toHaveAttribute("src", chapter.src);
    });

    expect(screen.getByText("Preliminary planning example")).toBeInTheDocument();

    // Reset to tab 0 via Home and verify keyboard navigation + focus movement
    tabs[3].focus();
    fireEvent.keyDown(tablist, { key: "Home" });
    expect(tabs[0]).toHaveFocus();
    expect(tabs[0]).toHaveAttribute("aria-selected", "true");

    fireEvent.keyDown(tablist, { key: "ArrowRight" });
    expect(tabs[1]).toHaveFocus();
    expect(tabs[1]).toHaveAttribute("aria-selected", "true");
    expect(within(screen.getByRole("tabpanel")).getByRole("heading", { name: "3D model workspace" })).toBeInTheDocument();

    fireEvent.keyDown(tablist, { key: "End" });
    expect(tabs[3]).toHaveFocus();
    expect(tabs[3]).toHaveAttribute("aria-selected", "true");
    expect(within(screen.getByRole("tabpanel")).getByRole("heading", { name: "Live preliminary BOQ" })).toBeInTheDocument();

    fireEvent.keyDown(tablist, { key: "ArrowRight" });
    expect(tabs[0]).toHaveFocus();
    expect(tabs[0]).toHaveAttribute("aria-selected", "true");

    fireEvent.keyDown(tablist, { key: "ArrowLeft" });
    expect(tabs[3]).toHaveFocus();
    expect(tabs[3]).toHaveAttribute("aria-selected", "true");
  });

  it("renders the preliminary BOQ & licensed review notice and links 3D showcase cards to homepage systems", () => {
    render(<WalkthroughPageView />);

    const notice = screen.getByRole("note", {
      name: /Preliminary planning and engineering review notice/i,
    });
    expect(notice).toHaveTextContent(/preliminary planning example only/i);
    expect(notice).toHaveTextContent(/licensed professional verification before construction/i);

    const gallery = within(
      screen.getByRole("region", { name: /Explore structural systems in 3D/i }),
    );
    expect(gallery.getByRole("link", { name: /Bridges/i })).toHaveAttribute(
      "href",
      "/?system=bridge#top",
    );
    expect(gallery.getByRole("link", { name: /Buildings/i })).toHaveAttribute(
      "href",
      "/?system=building#top",
    );
    expect(gallery.getByRole("link", { name: /Roads/i })).toHaveAttribute(
      "href",
      "/?system=road#top",
    );
  });
});
