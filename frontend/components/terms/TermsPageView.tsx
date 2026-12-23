"use client";

import Link from "next/link";
import { Printer, ShieldCheck } from "lucide-react";
import PublicSiteFooter from "@/components/landing/PublicSiteFooter";
import PublicHeroContours from "@/components/public/PublicHeroContours";
import PublicSiteHeader from "@/components/public/PublicSiteHeader";

export default function TermsPageView() {
  return (
    <div className="sc-pub-page sc-terms-page">
      <PublicSiteHeader active={null} sectionLabel="Terms of Use" />

      <section className="sc-doc-hero" aria-labelledby="terms-heading">
        <PublicHeroContours viewBox="0 0 1440 340" opacity={0.5} />

        <div className="sc-doc-hero-inner">
          <div>
            <span className="sc-pub-badge sc-doc-badge">
              Terms of use
            </span>
            <h1 id="terms-heading">Terms of use</h1>
            <p className="sc-doc-lead">
              Guidelines for browsing StruvoCivil&apos;s public pages, working in a project
              workspace, uploading reference files, and using engineering outputs.
            </p>
            <div className="sc-doc-hero-actions">
              <button
                type="button"
                className="sc-doc-print-btn"
                onClick={() => window.print()}
              >
                <Printer size={15} strokeWidth={1.85} aria-hidden="true" />
                <span>Print or save PDF</span>
              </button>
              <Link href="/privacy" className="sc-btn-secondary">
                Read Privacy Policy
              </Link>
            </div>
          </div>

          <div className="sc-doc-meta-card" aria-label="Terms summary">
            <div className="sc-doc-meta-row">
              <span>Scope</span>
              <strong>Public pages &amp; project workspace</strong>
            </div>
            <div className="sc-doc-meta-row">
              <span>Outputs</span>
              <strong>Require licensed verification</strong>
            </div>
            <div className="sc-doc-meta-row">
              <span>Questions</span>
              <strong>Deployment administrator</strong>
            </div>
          </div>
        </div>
      </section>

      <main className="sc-doc-main">
        <section className="sc-doc-section" aria-labelledby="terms-access-heading">
          <h2 id="terms-access-heading">Public website vs workspace accounts</h2>
          <p>
            You may visit StruvoCivil&apos;s public pages (including the homepage, Walkthrough,
            About, Help Center, Formats &amp; Standards, Release Notes, Security, Privacy, Contact,
            and these Terms) without creating an account.
          </p>
          <p>
            Saving projects, viewing revision history, running cloud assistant requests, and
            exporting workspace packages require access to an authenticated workspace provided by
            your deployment. You are responsible for keeping your account credentials secure and for
            activity performed under your account.
          </p>
        </section>

        <section className="sc-doc-section" aria-labelledby="terms-engineering-heading">
          <h2 id="terms-engineering-heading">Conceptual outputs &amp; licensed verification</h2>
          <aside className="sc-doc-note">
            <span className="sc-doc-note-title">
              <ShieldCheck size={14} strokeWidth={1.85} aria-hidden="true" />
              Important engineering notice
            </span>
            <p>
              StruvoCivil assists with early-stage planning, modeling, inspection, and preliminary
              quantity estimation. Do not treat conceptual or software-checked outputs as surveyed,
              certified, or construction-ready documents. Engineering outputs require real site
              surveys, geotechnical testing, code verification, and licensed professional engineer
              sign-off before construction.
            </p>
            <p>
              Review how every readiness label works in the{" "}
              <Link
                href="/help-center?article=readiness-statuses"
                className="sc-doc-inline-link"
              >
                public Help Center
              </Link>
              .
            </p>
          </aside>
        </section>

        <section className="sc-doc-section" aria-labelledby="terms-uploads-heading">
          <h2 id="terms-uploads-heading">Your inputs &amp; uploaded reference files</h2>
          <p>
            When you upload sketches, photos, PDFs, CAD drawings, BIM models, or raw 3D meshes, you
            confirm that you have permission to use those files inside your workspace.
          </p>
          <ul className="sc-doc-list">
            <li>
              <strong>Confirm uncertain dimensions:</strong> Estimated values extracted from
              images, hand sketches, or scanned drawings must be checked against authoritative site
              measurements.
            </li>
            <li>
              <strong>Raw 3D meshes are reference only:</strong> Triangle meshes (such as GLB, OBJ,
              or STL) do not establish structural material grades, reinforcement, or code
              compliance.
            </li>
            <li>
              <strong>No harmful uploads:</strong> Do not upload malicious files, unauthorized
              personal data, or content that infringes third-party rights.
            </li>
          </ul>
        </section>

        <section className="sc-doc-section" aria-labelledby="terms-services-heading">
          <h2 id="terms-services-heading">Third-party services &amp; availability</h2>
          <p>
            Certain workspace features depend on configured external services, such as mapping and
            elevation tiles, geocoding, authentication providers, and AI inference endpoints. When a
            third-party provider is unavailable or disabled on a deployment, related features may
            pause or fall back safely to reduced functionality.
          </p>
        </section>

        <section className="sc-doc-section" aria-labelledby="terms-updates-heading">
          <h2 id="terms-updates-heading">Updates &amp; deployment contact</h2>
          <p>
            These terms may be updated as StruvoCivil&apos;s public pages and workspace capabilities
            evolve. Specific commercial terms, data retention windows, or organizational policies are
            governed by the administrator of the StruvoCivil deployment you use.
          </p>
          <div className="sc-doc-callout sc-pub-callout" style={{ marginTop: 22 }}>
            <div>
              <h2>Need more details?</h2>
              <p>
                Review how data is handled, how files are checked, or how to reach your deployment
                administrator.
              </p>
            </div>
            <div className="sc-pub-callout-actions">
              <Link href="/security" className="sc-btn-primary">
                Security &amp; Trust
              </Link>
              <Link href="/contact" className="sc-btn-secondary">
                Contact
              </Link>
            </div>
          </div>
        </section>
      </main>

      <PublicSiteFooter />
    </div>
  );
}
