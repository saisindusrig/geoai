"use client";

import Link from "next/link";
import { Download } from "lucide-react";
import BrandLogo from "@/components/brand/BrandLogo";
import { appEntryPath, loginPath } from "@/lib/auth-routes";
import "./public-footer.css";

export type PublicSystemId = 0 | 1 | 2 | 3 | 4;

export const PUBLIC_FOOTER_SYSTEMS: {
  id: PublicSystemId;
  slug: "bridge" | "road" | "pipeline" | "dam" | "building";
  label: string;
}[] = [
  { id: 1, slug: "bridge", label: "Bridges" },
  { id: 0, slug: "road", label: "Roads" },
  { id: 2, slug: "pipeline", label: "Pipelines" },
  { id: 3, slug: "dam", label: "Dams" },
  { id: 4, slug: "building", label: "Buildings" },
];

export function resolveSystemIdFromSlug(slug: string | null): PublicSystemId | null {
  if (!slug) return null;
  const normalized = slug.trim().toLowerCase();
  return PUBLIC_FOOTER_SYSTEMS.find((item) => item.slug === normalized)?.id ?? null;
}

export default function PublicSiteFooter({
  isHome = false,
  width = "full",
  onWalkthrough,
  onBackToTop,
}: {
  isHome?: boolean;
  width?: "full" | "site";
  onWalkthrough?: () => void;
  onBackToTop?: () => void;
}) {
  const sectionHref = (hash: string) => (isHome ? `#${hash}` : `/#${hash}`);
  const currentYear = new Date().getFullYear();

  return (
    <footer className="sc-footer geo-footer" data-width={width}>
      <div className="sc-footer-inner">
        <div className="sc-footer-grid">
          <div className="sc-footer-brand">
            {isHome && onBackToTop ? (
              <Link
                href="#top"
                className="sc-footer-brand-link"
                aria-label="Back to StruvoCivil home"
                onClick={(event) => {
                  event.preventDefault();
                  onBackToTop();
                }}
              >
                <BrandLogo variant="primary" className="sc-footer-brand-logo" decorative loading="lazy" />
              </Link>
            ) : (
              <Link
                href={isHome ? "#top" : "/"}
                className="sc-footer-brand-link"
                aria-label="Back to StruvoCivil home"
              >
                <BrandLogo variant="primary" className="sc-footer-brand-logo" decorative loading="lazy" />
              </Link>
            )}
            <p className="sc-footer-disciplines">
              Architecture · Structural · MEPF · Civil&nbsp;&amp;&nbsp;Infra
            </p>
          </div>

          <div className="sc-footer-col">
            <h3>Product</h3>
            <nav aria-label="Footer navigation">
              <Link href={sectionHref("features")}>Features</Link>
              <Link href={sectionHref("how-it-works")}>How it works</Link>
              <Link href={sectionHref("intelligence")}>Layer walkthrough</Link>
              <Link href="/formats">Formats &amp; Standards</Link>
              <Link href="/changelog">Release Notes</Link>
            </nav>
          </div>

          <div className="sc-footer-col">
            <h3>Resources</h3>
            <nav aria-label="Resources links">
              {onWalkthrough ? (
                <button
                  type="button"
                  className="sc-footer-link-btn"
                  onClick={onWalkthrough}
                >
                  Walkthrough
                </button>
              ) : (
                <Link href="/walkthrough">Walkthrough</Link>
              )}
              <Link href="/help-center">Help Center</Link>
              <Link href={sectionHref("faq")}>FAQ</Link>
              <Link href="/contact">Contact</Link>
            </nav>
          </div>

          <div className="sc-footer-col">
            <h3>Company</h3>
            <nav aria-label="Company links">
              <Link href="/about">About</Link>
              <Link href="/security">Security</Link>
              <Link href={appEntryPath("/dashboard")}>Launch StruvoCivil</Link>
              <Link href={loginPath("/dashboard")}>Sign in</Link>
              {process.env.NODE_ENV !== "production" && (
                <Link href={loginPath("/download/windows")} className="sc-footer-download-link">
                  <Download size={14} strokeWidth={1.85} aria-hidden="true" />
                  <span>Download for Windows</span>
                </Link>
              )}
            </nav>
          </div>
        </div>

        <div className="sc-footer-bottom geo-footer-bottom-row">
          <div className="sc-footer-legal-group">
            <span>© {currentYear} StruvoCivil</span>
            <nav aria-label="Legal links" className="sc-footer-legal-nav">
              <span className="sc-footer-legal-sep" aria-hidden="true">·</span>
              <Link href="/privacy">Privacy</Link>
              <span className="sc-footer-legal-sep" aria-hidden="true">·</span>
              <Link href="/terms">Terms</Link>
            </nav>
          </div>
          <span className="sc-footer-disclaimer">
            Engineering outputs require licensed professional verification before construction.
          </span>
        </div>
      </div>
    </footer>
  );
}
