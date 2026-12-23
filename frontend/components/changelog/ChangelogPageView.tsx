"use client";

import Link from "next/link";
import { ArrowRight } from "lucide-react";
import PublicSiteFooter from "@/components/landing/PublicSiteFooter";
import PublicHeroContours from "@/components/public/PublicHeroContours";
import PublicSiteHeader from "@/components/public/PublicSiteHeader";
import { appEntryPath } from "@/lib/auth-routes";

const RELEASE_GROUPS = [
  {
    tag: "Public website",
    title: "Pre-login website & visitor guides",
    summary: "Dedicated public pages open without signing in across desktop and mobile.",
    items: [
      {
        lead: "Standalone Help Center:",
        text: "Searchable guides, FAQs, shareable article links, and quick-topic filters open without signing in.",
      },
      {
        lead: "Interactive Walkthrough:",
        text: "Full product reel, keyboard-accessible four-chapter tour, and direct links into live 3D homepage concepts.",
      },
      {
        lead: "Trust & reference pages:",
        text: "Dedicated About, Privacy, Terms of Use, Security & Trust, Formats & Standards, Contact, and Release Notes pages.",
      },
      {
        lead: "Responsive mobile experience:",
        text: "Automatic mobile layouts across every public route with full-width desktop spacing and accessible navigation drawers.",
      },
    ],
  },
  {
    tag: "3D modeling",
    title: "Real-terrain systems & inspection",
    summary: "Explore infrastructure concepts fitted to topographic relief.",
    items: [
      {
        lead: "Five structural systems:",
        text: "Switch directly between Bridge, Road, Pipeline, Dam, and Building concepts in the homepage 3D stage.",
      },
      {
        lead: "Five-layer structural breakdown:",
        text: "Scroll-driven inspection stepping through foundations, rebar and PT ducts, primary core, outer envelope, and decks.",
      },
      {
        lead: "Non-destructive Section & X-Ray:",
        text: "Cutaway planes and concrete transparency inspect internal geometry without altering saved models or BOQ totals.",
      },
    ],
  },
  {
    tag: "Inputs & outputs",
    title: "Multi-format inputs & coordinated exports",
    summary: "Move from rough sketches and surveys to shareable engineering packages.",
    items: [
      {
        lead: "Format-aware upload hygiene:",
        text: "Separate ingestion handling for sketches/PDFs, 2D CAD (DXF/DWG), semantic BIM/CAD (IFC/STEP), and reference-only 3D meshes.",
      },
      {
        lead: "Preliminary BOQ sync:",
        text: "Concrete, steel, rebar, and earthwork quantities stay aligned with the active concept and support spreadsheet export.",
      },
      {
        lead: "Downstream formats:",
        text: "Coordinate across GLB, PDF, CSV, GeoJSON, STEP, and IFC4 exports.",
      },
    ],
  },
  {
    tag: "Governance",
    title: "Verification & readiness safeguards",
    summary: "Keep assumptions and review limits visible at every stage.",
    items: [
      {
        lead: "Clear readiness progression:",
        text: "Separates Early Idea, First Estimate, Detailed Model, Checked by Software, and Engineer Approved states.",
      },
      {
        lead: "Explicit engineering disclaimers:",
        text: "Surfaces honest reminders across public pages and previews that licensed professional verification is required before construction.",
      },
    ],
  },
] as const;

export default function ChangelogPageView() {
  const dashboardHref = appEntryPath("/dashboard");

  return (
    <div className="sc-pub-page sc-changelog-page">
      <PublicSiteHeader active={null} sectionLabel="Release Notes" />

      <section className="sc-doc-hero" aria-labelledby="changelog-heading">
        <PublicHeroContours viewBox="0 0 1440 340" opacity={0.5} />

        <div className="sc-doc-hero-inner sc-doc-hero-single">
          <div>
            <span className="sc-pub-badge sc-doc-badge">
              Current capabilities
            </span>
            <h1 id="changelog-heading">Release notes</h1>
            <p className="sc-doc-lead">
              An overview of the features currently available in StruvoCivil, grouped by area.
            </p>
            <div className="sc-doc-hero-actions">
              <Link href={dashboardHref} className="sc-btn-primary">
                <span>Launch StruvoCivil</span>
                <ArrowRight size={15} strokeWidth={1.85} aria-hidden="true" />
              </Link>
              <Link href="/walkthrough" className="sc-btn-secondary">
                Watch walkthrough
              </Link>
            </div>
          </div>
        </div>
      </section>

      <main className="sc-doc-main">
        <section className="sc-doc-section" aria-label="Shipped capability groups">
          <div className="sc-doc-release-list">
            {RELEASE_GROUPS.map((group) => (
              <article key={group.title} className="sc-doc-release-row">
                <div className="sc-doc-release-meta">
                  <span className="sc-doc-pill">{group.tag}</span>
                  <h2>{group.title}</h2>
                  <p>{group.summary}</p>
                </div>
                <div className="sc-doc-release-body">
                  <ul>
                    {group.items.map((item) => (
                      <li key={item.lead}>
                        <strong>{item.lead}</strong> {item.text}
                      </li>
                    ))}
                  </ul>
                </div>
              </article>
            ))}
          </div>
        </section>

        <section className="sc-doc-section" aria-label="Next steps">
          <div className="sc-pub-callout">
            <div>
              <h2>Explore formats or jump into the tour</h2>
              <p>
                Check supported CAD/BIM exports or see the connected 3D workspace step by step.
              </p>
            </div>
            <div className="sc-pub-callout-actions">
              <Link href="/formats" className="sc-btn-primary">
                Formats &amp; Standards
              </Link>
              <Link href="/help-center" className="sc-btn-secondary">
                Help Center
              </Link>
            </div>
          </div>
        </section>
      </main>

      <PublicSiteFooter />
    </div>
  );
}
