"use client";

import Link from "next/link";
import { Database, FileCheck2, Lock, Printer, ShieldCheck } from "lucide-react";
import PublicSiteFooter from "@/components/landing/PublicSiteFooter";
import PublicHeroContours from "@/components/public/PublicHeroContours";
import PublicSiteHeader from "@/components/public/PublicSiteHeader";

const READINESS_LEVELS = [
  { label: "Early Idea", note: "Massing or unconfirmed sketch reference" },
  { label: "First Estimate", note: "Initial sizing with assumed inputs" },
  { label: "Detailed Model", note: "Populated geometry and detailing" },
  { label: "Checked by Software", note: "Deterministic solver checks run" },
  { label: "Engineer Approved", note: "Explicit licensed sign-off only" },
] as const;

export default function SecurityPageView() {
  return (
    <div className="sc-pub-page sc-security-page">
      <PublicSiteHeader active={null} sectionLabel="Security" />

      <section className="sc-doc-hero" aria-labelledby="security-heading">
        <PublicHeroContours viewBox="0 0 1440 340" opacity={0.5} />

        <div className="sc-doc-hero-inner">
          <div>
            <span className="sc-pub-badge sc-doc-badge">
              Security &amp; safeguards
            </span>
            <h1 id="security-heading">Security &amp; trust</h1>
            <p className="sc-doc-lead">
              How StruvoCivil handles account isolation, file-upload validation, calculation
              records, and engineering readiness labels.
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
              <Link href="/formats" className="sc-btn-secondary">
                Formats &amp; Standards
              </Link>
            </div>
          </div>

          <div className="sc-doc-meta-card" aria-label="Security summary">
            <div className="sc-doc-meta-row">
              <span>Authentication</span>
              <strong>Firebase Auth or deployment JWT</strong>
            </div>
            <div className="sc-doc-meta-row">
              <span>File checks</span>
              <strong>Type, size &amp; SHA-256 hashing</strong>
            </div>
            <div className="sc-doc-meta-row">
              <span>Sign-off</span>
              <strong>Licensed engineer only</strong>
            </div>
          </div>
        </div>
      </section>

      <main className="sc-doc-main">
        <section className="sc-doc-section" aria-labelledby="security-pillars-heading">
          <h2 id="security-pillars-heading">Core protections</h2>
          <div className="sc-doc-grid-3">
            <article className="sc-doc-card">
              <span className="sc-doc-card-icon" aria-hidden="true">
                <Lock size={18} strokeWidth={1.85} />
              </span>
              <h3>Access &amp; session isolation</h3>
              <p>
                Public marketing and guide pages run without accounts. Signed-in project routes use
                configured authentication, and switching accounts clears cached view state and
                in-memory project data automatically.
              </p>
            </article>

            <article className="sc-doc-card">
              <span className="sc-doc-card-icon" aria-hidden="true">
                <FileCheck2 size={18} strokeWidth={1.85} />
              </span>
              <h3>Validated file ingestion</h3>
              <p>
                Binary CAD, BIM, PDF, image, and 3D mesh uploads pass through dedicated parsing
                gateways with magic-byte checks, size limits, unit-mismatch detection, and SHA-256
                provenance hashing, never raw text decoding.
              </p>
            </article>

            <article className="sc-doc-card">
              <span className="sc-doc-card-icon" aria-hidden="true">
                <Database size={18} strokeWidth={1.85} />
              </span>
              <h3>Minimal browser storage</h3>
              <p>
                Public pages store only lightweight UI state, such as the last previewed terrain
                system, and never embed sensitive API keys, tokens, or backend secrets in client
                policy or help content.
              </p>
            </article>
          </div>
        </section>

        <section className="sc-doc-section" aria-labelledby="security-engineering-heading">
          <h2 id="security-engineering-heading">Engineering verification &amp; readiness states</h2>
          <p>
            In civil and structural software, trust means being transparent about what is calculated,
            what is assumed, and what still requires a licensed human engineer. Deterministic math
            solvers (not language-model guesses) produce StruvoCivil&apos;s engineering calculations,
            alongside independent verification checks and non-forged readiness labels.
          </p>

          <aside className="sc-doc-note">
            <span className="sc-doc-note-title">
              <ShieldCheck size={14} strokeWidth={1.85} aria-hidden="true" />
              Readiness progression
            </span>
            <p>
              Software checks alone can advance a model to <strong>Checked by Software</strong>.
              Only explicit licensed engineer sign-off records <strong>Engineer Approved</strong>.
            </p>
            <div className="sc-doc-ladder" aria-label="Readiness states">
              {READINESS_LEVELS.map((level) => (
                <div key={level.label} className="sc-doc-stage">
                  <strong>{level.label}</strong>
                  <span>{level.note}</span>
                </div>
              ))}
            </div>
          </aside>
        </section>

        <section className="sc-doc-section" aria-labelledby="security-report-heading">
          <h2 id="security-report-heading">Scope &amp; reporting a concern</h2>
          <p>
            Security controls, network isolation, hosting region, and retention settings depend on
            your specific StruvoCivil deployment environment. Third-party audit certifications
            (such as SOC 2 or ISO) depend on your specific deployment agreement and hosting
            environment.
          </p>
          <p>
            If you discover a security or data-handling issue, please contact your deployment
            administrator or use the{" "}
            <Link href="/contact" className="sc-doc-inline-link">
              Contact page
            </Link>
            . You can also review our{" "}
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
