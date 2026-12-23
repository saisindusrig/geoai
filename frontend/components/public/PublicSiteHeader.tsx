"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Menu, X } from "lucide-react";
import BrandWordmark from "@/components/landing/BrandWordmark";
import { appEntryPath, loginPath } from "@/lib/auth-routes";
import "./public-site.css";

export type PublicSiteRoute = "about" | "help" | "privacy" | "walkthrough";

export interface PublicSiteHeaderProps {
  active?: PublicSiteRoute | null;
  sectionLabel: string;
  onSectionClick?: () => void;
}

export function PublicSiteHeader({
  active,
  sectionLabel,
  onSectionClick,
}: PublicSiteHeaderProps) {
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const toggleRef = useRef<HTMLButtonElement>(null);

  const closeMenu = useCallback(() => {
    setMobileMenuOpen(false);
  }, []);

  const dismissMenu = useCallback(() => {
    setMobileMenuOpen(false);
    toggleRef.current?.focus();
  }, []);

  useEffect(() => {
    if (!mobileMenuOpen) return;

    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";

    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      event.preventDefault();
      event.stopImmediatePropagation();
      dismissMenu();
    };

    window.addEventListener("keydown", onKeyDown, true);

    let cleanupMedia: (() => void) | undefined;
    if (typeof window.matchMedia === "function") {
      const mq = window.matchMedia("(max-width: 860px)");
      const onChange = (event: MediaQueryListEvent) => {
        if (!event.matches) {
          setMobileMenuOpen(false);
        }
      };
      if (typeof mq.addEventListener === "function") {
        mq.addEventListener("change", onChange);
        cleanupMedia = () => mq.removeEventListener("change", onChange);
      } else if (typeof mq.addListener === "function") {
        mq.addListener(onChange);
        cleanupMedia = () => mq.removeListener(onChange);
      }
    }

    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener("keydown", onKeyDown, true);
      cleanupMedia?.();
    };
  }, [mobileMenuOpen, dismissMenu]);

  const signInHref = loginPath("/dashboard");
  const dashboardHref = appEntryPath("/dashboard");

  return (
    <>
      <header className="sc-pub-nav">
        <div className="sc-pub-nav-inner">
          <div className="sc-pub-brand-group">
            <Link href="/" aria-label="StruvoCivil home">
              <BrandWordmark
                variant="horizontal"
                size="nav"
                className="w-[162px] sm:w-[192px]"
                animate="enter"
                decorative
              />
            </Link>
            <span className="sc-pub-brand-divider" aria-hidden="true" />
            {onSectionClick ? (
              <button
                type="button"
                className="sc-pub-brand-label"
                onClick={onSectionClick}
              >
                {sectionLabel}
              </button>
            ) : (
              <span className="sc-pub-brand-label">{sectionLabel}</span>
            )}
          </div>

          <nav className="sc-pub-nav-right" aria-label="Public website navigation">
            <Link href="/" className="sc-pub-nav-link">
              Home
            </Link>
            <Link
              href="/walkthrough"
              className="sc-pub-nav-link"
              aria-current={active === "walkthrough" ? "page" : undefined}
            >
              Walkthrough
            </Link>
            <Link
              href="/about"
              className="sc-pub-nav-link"
              aria-current={active === "about" ? "page" : undefined}
            >
              About
            </Link>
            <Link
              href="/help-center"
              className="sc-pub-nav-link"
              aria-current={active === "help" ? "page" : undefined}
            >
              Help
            </Link>
            <Link
              href="/privacy"
              className="sc-pub-nav-link"
              aria-current={active === "privacy" ? "page" : undefined}
            >
              Privacy
            </Link>
            <Link href={signInHref} className="sc-pub-nav-link">
              Sign in
            </Link>
            <Link href={dashboardHref} className="sc-btn-primary">
              Launch StruvoCivil
            </Link>
          </nav>

          <button
            ref={toggleRef}
            type="button"
            className="sc-pub-mobile-toggle"
            aria-label={mobileMenuOpen ? "Close navigation menu" : "Open navigation menu"}
            aria-expanded={mobileMenuOpen}
            aria-controls="sc-pub-mobile-menu"
            onClick={() => setMobileMenuOpen((open) => !open)}
          >
            {mobileMenuOpen ? (
              <X size={18} strokeWidth={1.85} aria-hidden="true" />
            ) : (
              <Menu size={18} strokeWidth={1.85} aria-hidden="true" />
            )}
          </button>
        </div>

        <nav
          id="sc-pub-mobile-menu"
          className="sc-pub-mobile-menu"
          data-open={mobileMenuOpen}
          aria-label="Mobile public navigation"
        >
          <Link href="/" onClick={closeMenu}>
            Home
          </Link>
          <Link
            href="/walkthrough"
            aria-current={active === "walkthrough" ? "page" : undefined}
            onClick={closeMenu}
          >
            Walkthrough
          </Link>
          <Link
            href="/about"
            aria-current={active === "about" ? "page" : undefined}
            onClick={closeMenu}
          >
            About
          </Link>
          <Link
            href="/help-center"
            aria-current={active === "help" ? "page" : undefined}
            onClick={closeMenu}
          >
            Help
          </Link>
          <Link
            href="/privacy"
            aria-current={active === "privacy" ? "page" : undefined}
            onClick={closeMenu}
          >
            Privacy
          </Link>
          <Link href={signInHref} onClick={closeMenu}>
            Sign in
          </Link>
          <Link href={dashboardHref} className="sc-btn-primary" onClick={closeMenu}>
            Launch StruvoCivil
          </Link>
        </nav>
      </header>
      {mobileMenuOpen && (
        <button
          type="button"
          className="sc-pub-mobile-backdrop"
          aria-label="Dismiss navigation menu"
          tabIndex={-1}
          onClick={dismissMenu}
        />
      )}
    </>
  );
}

export default PublicSiteHeader;
