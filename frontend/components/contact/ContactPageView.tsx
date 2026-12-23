"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { ArrowRight, BookOpen, Check, Copy, FileCode2, Film, Mail, ShieldCheck } from "lucide-react";
import PublicSiteFooter from "@/components/landing/PublicSiteFooter";
import PublicHeroContours from "@/components/public/PublicHeroContours";
import PublicSiteHeader from "@/components/public/PublicSiteHeader";
import { publicContactEmail } from "@/lib/brand";

const QUICK_ROUTES = [
  {
    href: "/help-center",
    kicker: "Guides & FAQs",
    title: "Public Help Center",
    body: "Search guides on terrain setup, sketches, exports, and readiness statuses.",
    icon: BookOpen,
  },
  {
    href: "/walkthrough",
    kicker: "Visual tour",
    title: "Product Walkthrough",
    body: "Watch the end-to-end workspace tour and inspect all four workflow stages interactively.",
    icon: Film,
  },
  {
    href: "/formats",
    kicker: "Interoperability",
    title: "Formats & Standards",
    body: "Check supported export formats (GLB, PDF, CSV, GeoJSON, STEP, IFC4) and upload rules.",
    icon: FileCode2,
  },
  {
    href: "/security",
    kicker: "Trust & privacy",
    title: "Security & Trust",
    body: "Review authentication behavior, file-upload validation, and engineering safety safeguards.",
    icon: ShieldCheck,
  },
] as const;

export default function ContactPageView() {
  const contactEmail = publicContactEmail();
  const [copied, setCopied] = useState(false);
  const resetTimerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (resetTimerRef.current !== null) {
        window.clearTimeout(resetTimerRef.current);
      }
    };
  }, []);

  const handleCopyEmail = async () => {
    if (!contactEmail || typeof navigator === "undefined" || !navigator.clipboard) return;
    try {
      await navigator.clipboard.writeText(contactEmail);
      setCopied(true);
      if (resetTimerRef.current !== null) {
        window.clearTimeout(resetTimerRef.current);
      }
      resetTimerRef.current = window.setTimeout(() => {
        setCopied(false);
        resetTimerRef.current = null;
      }, 2400);
    } catch {
      setCopied(false);
    }
  };

  return (
    <div className="sc-pub-page sc-contact-page">
      <PublicSiteHeader active={null} sectionLabel="Contact" />

      <section className="sc-doc-hero" aria-labelledby="contact-heading">
        <PublicHeroContours viewBox="0 0 1440 340" opacity={0.5} />

        <div className="sc-doc-hero-inner sc-doc-hero-single">
          <div>
            <span className="sc-pub-badge sc-doc-badge">
              Support &amp; inquiries
            </span>
            <h1 id="contact-heading">Contact StruvoCivil</h1>
            <p className="sc-doc-lead">
              Get help with your workspace, ask about account or project-data requests, or browse
              self-serve answers before reaching out.
            </p>
          </div>
        </div>
      </section>

      <main className="sc-doc-main">
        <section className="sc-doc-section" aria-labelledby="contact-channel-heading">
          <h2 id="contact-channel-heading">Direct support &amp; inquiries</h2>

          {contactEmail ? (
            <div className="sc-doc-contact-box">
              <div>
                <p className="sc-doc-card-kicker">Configured support email</p>
                <p className="sc-doc-email" style={{ marginTop: 6 }}>
                  {contactEmail}
                </p>
                <p className="sc-doc-prose" style={{ marginTop: 6, fontSize: 14 }}>
                  Use this address for account assistance, project-data requests, or general product
                  questions.
                </p>
              </div>
              <div className="sc-doc-actions-row">
                <a href={`mailto:${contactEmail}`} className="sc-btn-primary">
                  <Mail size={15} strokeWidth={1.85} aria-hidden="true" />
                  <span>Send email</span>
                </a>
                <button
                  type="button"
                  className="sc-btn-secondary"
                  onClick={handleCopyEmail}
                >
                  {copied ? (
                    <Check size={15} strokeWidth={1.85} aria-hidden="true" />
                  ) : (
                    <Copy size={15} strokeWidth={1.85} aria-hidden="true" />
                  )}
                  <span>{copied ? "Copied" : "Copy email"}</span>
                </button>
              </div>
              <span role="status" aria-live="polite" className="sr-only">
                {copied ? "Contact email copied to clipboard" : ""}
              </span>
            </div>
          ) : (
            <div className="sc-doc-contact-box">
              <div>
                <p className="sc-doc-card-kicker">Deployment-managed support</p>
                <p className="sc-doc-prose" style={{ marginTop: 8 }}>
                  No public email address is configured for this StruvoCivil deployment yet. For
                  account access, data requests, or technical support, reach out to your deployment
                  administrator or the contact details provided with your workspace.
                </p>
              </div>
              <div className="sc-doc-actions-row">
                <Link href="/help-center" className="sc-btn-primary">
                  <span>Browse Help Center</span>
                  <ArrowRight size={15} strokeWidth={1.85} aria-hidden="true" />
                </Link>
              </div>
            </div>
          )}
        </section>

        <section className="sc-doc-section" aria-labelledby="contact-resources-heading">
          <h2 id="contact-resources-heading">Fastest ways to find answers</h2>
          <div className="sc-doc-grid-2">
            {QUICK_ROUTES.map((item) => {
              const Icon = item.icon;
              return (
                <Link key={item.href} href={item.href} className="sc-doc-card">
                  <span className="sc-doc-card-icon" aria-hidden="true">
                    <Icon size={18} strokeWidth={1.85} />
                  </span>
                  <span className="sc-doc-card-kicker">{item.kicker}</span>
                  <h3>{item.title}</h3>
                  <p>{item.body}</p>
                  <span className="sc-doc-card-link">
                    <span>Open page</span>
                    <ArrowRight size={14} strokeWidth={1.85} aria-hidden="true" />
                  </span>
                </Link>
              );
            })}
          </div>
        </section>

        <section className="sc-doc-section" aria-labelledby="contact-policies-heading">
          <h2 id="contact-policies-heading">Policies &amp; legal</h2>
          <p>
            Looking for data-handling details or usage rules? Read our{" "}
            <Link href="/privacy" className="sc-doc-inline-link">
              Privacy Policy
            </Link>{" "}
            and{" "}
            <Link href="/terms" className="sc-doc-inline-link">
              Terms of Use
            </Link>
            .
          </p>
        </section>
      </main>

      <PublicSiteFooter />
    </div>
  );
}
