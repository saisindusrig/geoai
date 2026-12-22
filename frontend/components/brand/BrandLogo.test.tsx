import fs from "node:fs";
import path from "node:path";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import BrandLogo, {
  type BrandLogoAnimate,
  type BrandLogoVariant,
} from "./BrandLogo";
import BrandWordmark from "@/components/landing/BrandWordmark";
import { BRAND_NAME, BRAND_TAGLINE } from "@/lib/brand";

const BRAND_DIR = path.resolve(__dirname, "../../public/brand");

const EXPECTED_SVGS = [
  "brand-icon.svg",
  "brand-icon-dark.svg",
  "compact-logo.svg",
  "compact-logo-dark.svg",
  "horizontal-logo.svg",
  "horizontal-logo-dark.svg",
  "primary-logo.svg",
  "primary-logo-dark.svg",
  "favicon.svg",
  "favicon-dark.svg",
] as const;

afterEach(() => {
  cleanup();
});

describe("BrandLogo", () => {
  const variants: BrandLogoVariant[] = ["icon", "compact", "horizontal", "primary"];
  const animations: BrandLogoAnimate[] = ["hover", "enter", "loading", "none"];

  it.each(variants)("renders %s without any dark:bg-white badge class", (variant) => {
    const { container } = render(<BrandLogo variant={variant} />);
    expect(container.innerHTML).not.toContain("dark:bg-white");
  });

  it.each(variants)("renders inline animatable SVG artwork for %s", (variant) => {
    const { container } = render(<BrandLogo variant={variant} />);
    const svg = container.querySelector("svg.struvo-logo");
    expect(svg).not.toBeNull();
    expect(svg?.getAttribute("data-variant")).toBe(variant);
    expect(svg?.getAttribute("data-animate")).toBe("hover");
    expect(svg?.querySelector(".struvo-emblem-orbit")).not.toBeNull();
    expect(svg?.querySelector(".struvo-petal-center")).not.toBeNull();
    expect(svg?.querySelector(".struvo-petal-inner-l")).not.toBeNull();
    expect(svg?.querySelector(".struvo-petal-inner-r")).not.toBeNull();
    expect(svg?.querySelector(".struvo-petal-outer-l")).not.toBeNull();
    expect(svg?.querySelector(".struvo-petal-outer-r")).not.toBeNull();
    expect(svg?.querySelectorAll(".struvo-stem")).toHaveLength(3);
    expect(svg?.querySelectorAll(".struvo-joint-dot")).toHaveLength(3);
  });

  it("renders compact without tagline paths and includes both wordmark groups", () => {
    const { container } = render(<BrandLogo variant="compact" />);
    expect(container.querySelector("svg")?.getAttribute("viewBox")).toBe("0 0 564 136");
    expect(container.querySelector(".struvo-word-struvo")).not.toBeNull();
    expect(container.querySelector(".struvo-word-civil")).not.toBeNull();
    expect(container.querySelector(".struvo-tagline")).toBeNull();
  });

  it.each(["horizontal", "primary"] as const)(
    "renders wordmark and animatable tagline for %s with exact marketing viewBox",
    (variant) => {
      const { container } = render(<BrandLogo variant={variant} />);
      const svg = container.querySelector("svg.struvo-logo");
      expect(svg?.getAttribute("viewBox")).toBe(
        variant === "horizontal" ? "0 0 680 200" : "0 0 520 340",
      );
      expect(svg?.querySelector(".struvo-word-struvo")).not.toBeNull();
      expect(svg?.querySelector(".struvo-word-civil")).not.toBeNull();
      expect(svg?.querySelector(".struvo-tagline")).not.toBeNull();
      expect(svg?.querySelector(".struvo-ring-circle")?.getAttribute("stroke-width")).toBe("2.5");
    },
  );

  it.each(animations)("sets data-animate=%s on all inline variants", (animate) => {
    const { container, rerender } = render(<BrandLogo variant="icon" animate={animate} />);
    for (const variant of variants) {
      rerender(<BrandLogo variant={variant} animate={animate} />);
      expect(container.querySelector("svg.struvo-logo")?.getAttribute("data-animate")).toBe(
        animate,
      );
    }
  });

  it.each(variants)("handles accessible and decorative modes for %s", (variant) => {
    const expectedLabel = variant === "icon" ? BRAND_NAME : `${BRAND_NAME} — ${BRAND_TAGLINE}`;
    const { unmount } = render(<BrandLogo variant={variant} decorative={false} />);
    const images = screen.getAllByRole("img");
    expect(images).toHaveLength(1);
    expect(images[0].getAttribute("aria-label")).toBe(expectedLabel);
    unmount();

    const { container } = render(<BrandLogo variant={variant} decorative />);
    expect(screen.queryAllByRole("img")).toHaveLength(0);
    expect(container.firstElementChild?.getAttribute("aria-hidden")).toBe("true");
  });
});

describe("BrandWordmark", () => {
  it("defaults to inline animated horizontal artwork and supports compact variant", () => {
    const { container, rerender } = render(<BrandWordmark />);
    const horizontalSvg = container.querySelector("svg.struvo-logo");
    expect(horizontalSvg?.getAttribute("data-variant")).toBe("horizontal");
    expect(horizontalSvg?.getAttribute("data-animate")).toBe("hover");
    expect(horizontalSvg?.querySelector(".struvo-tagline")).not.toBeNull();

    rerender(<BrandWordmark variant="compact" size="md" animate="enter" />);
    const compactSvg = container.querySelector("svg.struvo-logo");
    expect(compactSvg).not.toBeNull();
    expect(compactSvg?.getAttribute("data-variant")).toBe("compact");
    expect(compactSvg?.getAttribute("data-animate")).toBe("enter");
    expect(compactSvg?.getAttribute("class")).toContain("w-[138px]");
  });
});

describe("static brand SVGs", () => {
  it.each(EXPECTED_SVGS)("%s exists and is well-formed XML", (fileName) => {
    const filePath = path.join(BRAND_DIR, fileName);
    expect(fs.existsSync(filePath)).toBe(true);
    const xml = fs.readFileSync(filePath, "utf8");
    const doc = new DOMParser().parseFromString(xml, "image/svg+xml");
    expect(doc.querySelector("parsererror")).toBeNull();
    expect(doc.documentElement.tagName.toLowerCase()).toBe("svg");
  });

  it("keeps dark favicon and dark brand SVGs transparent without a background rect", () => {
    for (const fileName of [
      "favicon-dark.svg",
      "brand-icon-dark.svg",
      "compact-logo-dark.svg",
      "horizontal-logo-dark.svg",
      "primary-logo-dark.svg",
    ]) {
      const xml = fs.readFileSync(path.join(BRAND_DIR, fileName), "utf8");
      const doc = new DOMParser().parseFromString(xml, "image/svg+xml");
      expect(doc.querySelector("rect"), fileName).toBeNull();
    }
  });
});
