"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  ArrowUpRight,
  Database,
  Eye,
  Lock,
  Printer,
  ShieldCheck,
} from "lucide-react";
import PublicSiteFooter from "@/components/landing/PublicSiteFooter";
import PublicHeroContours from "@/components/public/PublicHeroContours";
import PublicSiteHeader from "@/components/public/PublicSiteHeader";

const TOC_ITEMS = [
  { id: "information", num: "01", label: "Information we process" },
  { id: "public-vs-workspace", num: "02", label: "Public pages vs workspace" },
  { id: "third-party-services", num: "03", label: "Map & AI services" },
  { id: "browser-storage", num: "04", label: "Sessions & browser storage" },
  { id: "verification", num: "05", label: "Engineering safety notice" },
  { id: "data-requests", num: "06", label: "Account & data requests" },
] as const;

const DATA_ROWS = [
  {
    category: "Project details & inputs",
    purpose: "Structure parameters, dimensions, notes, revisions, and preliminary BOQ schedules inside your project.",
  },
  {
    category: "Site & terrain context",
    purpose: "Location search, parcel or corridor outlines, coordinate reference systems (CRS), and elevation profiles.",
  },
  {
    category: "Uploaded reference files",
    purpose:
      "Hand sketches, photos, PDFs, CAD drawings (DXF/DWG), BIM/CAD models (IFC/STEP), and raw 3D meshes (visual reference only).",
  },
  {
    category: "Account & preferences",
    purpose: "Authentication identity, display units, currency defaults, graphics quality, and private custom material rates.",
  },
] as const;

const READINESS_STAGES = [
  { step: "1", label: "Early Idea" },
  { step: "2", label: "First Estimate" },
  { step: "3", label: "Detailed Model" },
  { step: "4", label: "Checked by Software" },
  { step: "5", label: "Engineer Approved" },
] as const;

export default function PrivacyPolicyView() {
  const scrollRef = useRef<HTMLDivElement>(null);
  const [activeId, setActiveId] = useState<string>(TOC_ITEMS[0].id);

  useEffect(() => {
    const container = scrollRef.current;
    if (!container) return;

    const updateActive = () => {
      const atBottom =
        container.scrollHeight > container.clientHeight &&
        container.scrollTop + container.clientHeight >= container.scrollHeight - 24;
      if (atBottom) {
        setActiveId(TOC_ITEMS[TOC_ITEMS.length - 1].id);
        return;
      }

      const containerTop = container.getBoundingClientRect().top;
      let current: string = TOC_ITEMS[0].id;
      for (const item of TOC_ITEMS) {
        const el = document.getElementById(item.id);
        if (!el) continue;
        if (el.getBoundingClientRect().top - containerTop <= 160) {
          current = item.id;
        }
      }
      setActiveId(current);
    };

    updateActive();
    container.addEventListener("scroll", updateActive, { passive: true });
    return () => container.removeEventListener("scroll", updateActive);
  }, []);

  return (
    <div ref={scrollRef} className="sc-pub-page privacy-page">
      <PublicSiteHeader active="privacy" sectionLabel="Privacy" />

      <section className="privacy-hero" aria-labelledby="privacy-heading">
        <PublicHeroContours viewBox="0 0 1440 340" opacity={0.55} />

        <div className="privacy-hero-inner">
          <div>
            <span className="sc-pub-badge privacy-badge">
              Public policy · No sign-in required
            </span>
            <h1 id="privacy-heading">Privacy &amp; data use</h1>
            <p className="privacy-lead">
              How StruvoCivil handles project data, third-party map and AI services, and
              engineering review requirements.
            </p>
          </div>

          <div className="privacy-meta-card" aria-label="Policy summary">
            <div className="privacy-meta-row">
              <span>Scope</span>
              <strong>Public website &amp; workspace</strong>
            </div>
            <div className="privacy-meta-row">
              <span>Access</span>
              <strong>Open without an account</strong>
            </div>
            <div className="privacy-meta-row">
              <span>Requests</span>
              <strong>Deployment administrator</strong>
            </div>
          </div>
        </div>
      </section>

      <div className="privacy-body">
        <section className="privacy-pillars" aria-label="Key highlights">
          <div className="privacy-pillar">
            <span className="privacy-pillar-icon" aria-hidden="true">
              <Eye size={19} strokeWidth={1.85} />
            </span>
            <h2>Browse without signing in</h2>
            <p>
              The homepage, Walkthrough, About page, Privacy page, and public Help Center are open
              to every visitor with no account required.
            </p>
          </div>

          <div className="privacy-pillar">
            <span className="privacy-pillar-icon" aria-hidden="true">
              <Database size={19} strokeWidth={1.85} />
            </span>
            <h2>Purpose-bound processing</h2>
            <p>
              Project details, site context, and uploaded files are processed to power the 3D
              modeling, BOQ, and export tools you choose to use.
            </p>
          </div>

          <div className="privacy-pillar">
            <span className="privacy-pillar-icon" aria-hidden="true">
              <ShieldCheck size={19} strokeWidth={1.85} />
            </span>
            <h2>Licensed review required</h2>
            <p>
              Conceptual and software-checked outputs never replace real site surveys, soil tests,
              or licensed engineer sign-off.
            </p>
          </div>
        </section>

        <div className="privacy-layout">
          <aside className="privacy-toc" aria-label="On this page">
            <p className="privacy-toc-heading">On this page</p>
            <nav aria-label="Privacy sections">
              {TOC_ITEMS.map((item) => (
                <a
                  key={item.id}
                  href={`#${item.id}`}
                  data-active={activeId === item.id}
                  className="privacy-toc-link"
                  onClick={() => setActiveId(item.id)}
                >
                  <span className="privacy-toc-label">{item.label}</span>
                </a>
              ))}
            </nav>

            <div className="privacy-toc-actions">
              <button
                type="button"
                className="privacy-print-btn"
                onClick={() => window.print()}
              >
                <Printer size={14} strokeWidth={1.85} aria-hidden="true" />
                Print or save PDF
              </button>
              <Link href="/help-center" className="privacy-toc-ext">
                <span>Public Help Center</span>
                <ArrowUpRight size={14} strokeWidth={1.85} aria-hidden="true" />
              </Link>
              <Link href="/walkthrough" className="privacy-toc-ext">
                <span>Product walkthrough</span>
                <ArrowUpRight size={14} strokeWidth={1.85} aria-hidden="true" />
              </Link>
              <Link href="/about" className="privacy-toc-ext">
                <span>About StruvoCivil</span>
                <ArrowUpRight size={14} strokeWidth={1.85} aria-hidden="true" />
              </Link>
            </div>
          </aside>

          <article className="privacy-content">
            <section id="information" className="privacy-section">
              <div className="privacy-section-head">
                <h2>Information StruvoCivil processes</h2>
              </div>
              <p>
                StruvoCivil processes the project information, site context, uploaded reference
                files, and planning inputs needed to provide the modeling, estimation, and reporting
                features you use.
              </p>

              <p className="privacy-table-hint">Swipe horizontally to view all columns</p>
              <div className="privacy-table-wrap">
                <table className="privacy-table">
                  <thead>
                    <tr>
                      <th>Data category</th>
                      <th>How it is used</th>
                    </tr>
                  </thead>
                  <tbody>
                    {DATA_ROWS.map((row) => (
                      <tr key={row.category}>
                        <td>{row.category}</td>
                        <td>{row.purpose}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>

            <section id="public-vs-workspace" className="privacy-section">
              <div className="privacy-section-head">
                <h2>Public pages vs signed-in workspace</h2>
              </div>
              <p>
                You can learn how StruvoCivil works without creating an account. Authentication is
                only required once you enter the personal engineering workspace.
              </p>

              <div className="privacy-compare-grid">
                <div className="privacy-compare-card" data-variant="public">
                  <span className="privacy-compare-tag">
                    <Eye size={13} strokeWidth={1.85} aria-hidden="true" />
                    No sign-in required
                  </span>
                  <h3>Public website</h3>
                  <ul>
                    <li>Homepage &amp; interactive 3D preview</li>
                    <li>About StruvoCivil overview</li>
                    <li>Public Help Center guides &amp; FAQs</li>
                    <li>This Privacy &amp; data use page</li>
                  </ul>
                </div>

                <div className="privacy-compare-card">
                  <span className="privacy-compare-tag">
                    <Lock size={13} strokeWidth={1.85} aria-hidden="true" />
                    Account required
                  </span>
                  <h3>Signed-in workspace</h3>
                  <ul>
                    <li>Creating, saving, and deleting projects</li>
                    <li>Revision history &amp; CAD/BIM exports</li>
                    <li>Cloud AI assistant requests</li>
                    <li>Synced units, currency &amp; custom rates</li>
                  </ul>
                </div>
              </div>
            </section>

            <section id="third-party-services" className="privacy-section">
              <div className="privacy-section-head">
                <h2>Third-party map and AI services</h2>
              </div>
              <p>
                Third-party map, terrain elevation, geocoding, and AI services may receive requests
                required to render maps, load geographic context, or generate a concept in your
                workspace.
              </p>
              <ul className="privacy-bullets">
                <li>
                  <strong>Maps &amp; terrain relief:</strong> Location searches and 3D elevation
                  tiles contact configured mapping providers; when unavailable, StruvoCivil falls
                  back safely to a flat globe.
                </li>
                <li>
                  <strong>AI concept workflows:</strong> Prompts and planning context sent to
                  StruvoCivil Assistant are forwarded only when needed to interpret intent or prepare
                  a concept.
                </li>
                <li>
                  <strong>Authentication providers:</strong> Depending on your deployment, sign-in
                  uses configured authentication services such as Firebase Authentication or
                  deployment-managed accounts.
                </li>
              </ul>
            </section>

            <section id="browser-storage" className="privacy-section">
              <div className="privacy-section-head">
                <h2>Sessions &amp; browser storage</h2>
              </div>
              <p>
                StruvoCivil uses minimal browser storage to maintain a responsive experience, such as
                remembering the last previewed homepage system, map bookmarks, and workspace view
                state.
              </p>
              <ul className="privacy-bullets">
                <li>
                  <strong>Account-change cleanup:</strong> When your active session identity changes
                  in Firebase mode, account-specific view caches and in-memory project state are
                  cleared automatically.
                </li>
                <li>
                  <strong>No hidden credential exposure:</strong> Sensitive API keys and tokens are
                  never embedded in public policy or help pages.
                </li>
              </ul>
            </section>

            <section id="verification" className="privacy-section">
              <div className="privacy-section-head">
                <h2>Engineering safety &amp; readiness notice</h2>
              </div>
              <aside className="privacy-note">
                <span className="privacy-note-title">
                  <ShieldCheck size={14} strokeWidth={1.85} aria-hidden="true" />
                  Important limitation
                </span>
                <p>
                  Do not treat conceptual or preliminary outputs as surveyed, certified, or
                  construction-ready information. Engineering outputs require licensed professional
                  verification before construction. Learn how every readiness label works in the{" "}
                  <Link
                    href="/help-center?article=readiness-statuses"
                    className="privacy-inline-link"
                  >
                    public Help Center
                  </Link>
                  .
                </p>

                <div className="privacy-ladder" aria-label="Readiness levels">
                  {READINESS_STAGES.map((stage) => (
                    <div key={stage.step} className="privacy-stage">
                      <strong>{stage.label}</strong>
                    </div>
                  ))}
                </div>
              </aside>
            </section>

            <section id="data-requests" className="privacy-section" style={{ borderBottom: 0 }}>
              <div className="privacy-section-head">
                <h2>Account &amp; project-data requests</h2>
              </div>
              <div className="privacy-request-card">
                <div className="privacy-request-copy">
                  <p>
                    For account or project-data requests, contact your StruvoCivil administrator or
                    the support contact provided with your deployment.
                  </p>
                </div>
                <div className="privacy-request-actions">
                  <Link href="/help-center" className="sc-btn-primary">
                    Visit Help Center
                  </Link>
                  <Link href="/" className="sc-btn-secondary">
                    Back to website
                  </Link>
                </div>
              </div>
            </section>
          </article>
        </div>
      </div>

      <PublicSiteFooter />
    </div>
  );
}
