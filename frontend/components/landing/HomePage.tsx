"use client";

import Link from "next/link";
import dynamic from "next/dynamic";
import { ArrowDown, ArrowUpRight, Compass, Layers, Plus, Ruler, ShieldCheck } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { BRAND_TAGLINE } from "@/lib/brand";
import { appEntryPath } from "@/lib/auth-routes";
import BrandWordmark from "./BrandWordmark";
import type { TerrainState } from "./EngineeringTerrain";
import { SiteProfile } from "./TransformationStory";
import "./engineering-home.css";

const Terrain = dynamic(() => import("./EngineeringTerrain"), {
  ssr: false,
  loading: () => (
    <div className="geo-scene-fallback" aria-hidden="true">
      <svg viewBox="0 0 1400 800" preserveAspectRatio="xMidYMid slice">
        {Array.from({ length: 24 }, (_, i) => (
          <path
            key={i}
            d={`M0 ${360 + i * 16} Q280 ${80 + i * 20} 540 ${310 + i * 12} T980 ${210 + i * 18} T1500 ${120 + i * 18}`}
            fill="none"
            stroke="#648894"
            strokeOpacity=".25"
          />
        ))}
      </svg>
    </div>
  ),
});

const SYSTEMS = [
  { id: 1, name: "Bridge", length: "200 m", grade: "2.0%", detail: "4 pier bents · 5 spans", profile: "bridge" as const },
  { id: 0, name: "Road", length: "340 m", grade: "−1.2% to 2.8%", detail: "Continuous corridor", profile: "road" as const },
  { id: 2, name: "Pipeline", length: "≈350 m", grade: "Variable", detail: "5 inspection nodes", profile: "pipeline" as const },
  { id: 3, name: "Dam", length: "160 m", grade: "RL 619.5 m", detail: "Valley impoundment", profile: "bridge" as const },
];

const FAQS = [
  [
    "What terrain and survey data can I use?",
    "Start with configured elevation sources or import your own survey data with its coordinate reference system and vertical datum.",
  ],
  [
    "Are StruvoCivil outputs engineering-grade?",
    "No. Outputs are conceptual estimates for early-stage planning and BOQ budgeting. Licensed engineer verification is required before construction.",
  ],
  [
    "Can I edit generated alignments and parameters?",
    "Yes. Every corridor, grade, span, and parameter can be adjusted directly in the workspace with live 3D and quantity updates.",
  ],
  [
    "How are revisions tracked across a project?",
    "Saved model revisions record geometry and parameter changes alongside the terrain and survey source attached to the project.",
  ],
];

function Launch({ small = false, label = "Launch StruvoCivil" }: { small?: boolean; label?: string }) {
  return (
    <Link href={appEntryPath("/projects/new")} className={`geo-launch ${small ? "geo-launch-small" : ""}`}>
      {label} <ArrowUpRight size={small ? 15 : 17} />
    </Link>
  );
}

export default function HomePage() {
  const root = useRef<HTMLDivElement>(null);
  const pointer = useRef({ x: 0, y: 0 });
  const [scrolled, setScrolled] = useState(false);
  const [compact, setCompact] = useState(false);
  const [pageHidden, setPageHidden] = useState(false);
  const [systemIndex, setSystemIndex] = useState(0);
  const [topDown, setTopDown] = useState(false);
  const [reduced, setReduced] = useState(false);
  const [openFaq, setOpenFaq] = useState<number | null>(0);

  useEffect(() => {
    const media = window.matchMedia("(prefers-reduced-motion: reduce)");
    const syncReduced = () => setReduced(media.matches);
    syncReduced();
    media.addEventListener("change", syncReduced);

    const mobile = window.matchMedia("(max-width: 760px)");
    const syncMobile = () => setCompact(mobile.matches);
    syncMobile();
    mobile.addEventListener("change", syncMobile);

    const syncVisibility = () => setPageHidden(document.hidden);
    syncVisibility();
    document.addEventListener("visibilitychange", syncVisibility);

    const container = root.current;
    const onScroll = () => {
      if (container) setScrolled(container.scrollTop > 16);
    };
    container?.addEventListener("scroll", onScroll, { passive: true });

    return () => {
      media.removeEventListener("change", syncReduced);
      mobile.removeEventListener("change", syncMobile);
      document.removeEventListener("visibilitychange", syncVisibility);
      container?.removeEventListener("scroll", onScroll);
    };
  }, []);

  const activeSystem = SYSTEMS[systemIndex];
  const sceneState: TerrainState = {
    stage: 5,
    progress: 1,
    storytelling: false,
    system: activeSystem.id,
    structuralView: true,
    topDown,
    terrain: true,
    contours: true,
    structure: true,
    alignment: true,
    hydrology: true,
    paused: compact || pageHidden,
    reduced,
    palette: "limestone",
    finish: "concrete",
  };

  return (
    <div
      ref={root}
      className="geo-home"
      data-motion-paused={reduced}
      onPointerMove={(e) => {
        pointer.current = { x: e.clientX / window.innerWidth - 0.5, y: e.clientY / window.innerHeight - 0.5 };
      }}
    >
      <header className={`geo-nav ${scrolled ? "geo-nav-solid" : ""}`}>
        <div className="geo-nav-inner">
          <a href="#top" aria-label="StruvoCivil home">
            <BrandWordmark size="nav" tone="light" />
          </a>
          <nav aria-label="Homepage">
            <a href="#platform">Platform</a>
            <a href="#faq">FAQ</a>
          </nav>
          <div className="geo-nav-actions">
            <Launch small />
          </div>
        </div>
      </header>

      <main>
        <section id="top" className="geo-hero-section">
          <div className="geo-hero-backdrop" aria-hidden="true">
            <Terrain state={sceneState} pointer={pointer} />
            <div className="geo-hero-scrim" />
          </div>

          <div className="geo-hero-inner">
            <div className="geo-hero-copy">
              <span className="geo-pill">Early-stage civil &amp; structural planning</span>
              <h1>
                Design civil infrastructure on <em>real terrain.</em>
              </h1>
              <p className="geo-hero-sub">
                Model roads, bridges, pipelines, and dams in 3D, inspect longitudinal profiles, and generate preliminary
                BOQ cost estimates in one workspace.
              </p>
              <div className="geo-hero-actions">
                <Launch />
                <a className="geo-secondary-link" href="#platform">
                  Explore capabilities <ArrowDown size={15} />
                </a>
              </div>
              <div className="geo-disclaimer-card" role="note" aria-label="Engineering disclaimer">
                <ShieldCheck size={16} aria-hidden="true" />
                <div>
                  <strong>Preliminary Planning &amp; BOQ Estimation Only</strong>
                  <p>
                    Conceptual outputs for early-stage planning; licensed engineer verification is required before
                    construction.
                  </p>
                </div>
              </div>
            </div>

            <div className="geo-hero-stage" aria-label="Interactive terrain preview">
              <div className="geo-hero-stage-badge" aria-hidden="true">
                <span className="geo-stage-dot" />
                <span>Live 3D Terrain · {activeSystem.name}</span>
              </div>
              <div className="geo-hero-dock" aria-label="3D terrain controls">
                <div className="geo-system-pills" role="tablist" aria-label="Infrastructure system">
                  {SYSTEMS.map((sys, idx) => (
                    <button
                      key={sys.name}
                      id={`system-tab-${idx}`}
                      type="button"
                      role="tab"
                      aria-selected={idx === systemIndex}
                      aria-controls="studio-telemetry"
                      onClick={() => setSystemIndex(idx)}
                    >
                      {sys.name}
                    </button>
                  ))}
                </div>
                <div className="geo-view-switch" role="group" aria-label="Camera view">
                  <button type="button" aria-pressed={!topDown} onClick={() => setTopDown(false)}>
                    3D
                  </button>
                  <button type="button" aria-pressed={topDown} onClick={() => setTopDown(true)}>
                    Plan
                  </button>
                </div>
                <div id="studio-telemetry" className="geo-dock-telemetry" role="tabpanel" aria-labelledby={`system-tab-${systemIndex}`}>
                  <span>{activeSystem.length}</span>
                  <span>{activeSystem.grade}</span>
                  <span>{activeSystem.detail}</span>
                </div>
              </div>
            </div>
          </div>
        </section>

        <section id="platform" className="geo-bento-section">
          <div className="geo-section-header">
            <span className="geo-section-label">Platform</span>
            <h2>From terrain context to preliminary BOQ.</h2>
            <p>Everything needed to evaluate alignments, clearances, and quantities before detailed design.</p>
          </div>

          <div className="geo-bento-grid">
            <article className="geo-bento-card geo-bento-wide">
              <div className="geo-bento-head">
                <span className="geo-bento-icon">
                  <Compass size={18} />
                </span>
                <h3>Terrain &amp; longitudinal profiles</h3>
                <p>
                  Inspect ground elevations, river crossings, and vertical grades side by side before committing to a
                  route.
                </p>
              </div>
              <div className="geo-bento-preview">
                <SiteProfile kind={activeSystem.profile} />
              </div>
            </article>

            <article className="geo-bento-card">
              <span className="geo-bento-icon">
                <Layers size={18} />
              </span>
              <h3>Multi-system 3D modeling</h3>
              <p>
                Evaluate roads, bridges, pipelines, and dams on the same site with instant structural and earthwork
                context.
              </p>
              <div className="geo-bento-tags" aria-hidden="true">
                <span>Roads</span>
                <span>Bridges</span>
                <span>Pipelines</span>
                <span>Dams</span>
              </div>
            </article>

            <article className="geo-bento-card">
              <span className="geo-bento-icon">
                <Ruler size={18} />
              </span>
              <h3>Early-stage BOQ quantities</h3>
              <p>
                Translate conceptual geometry into structured concrete, steel, earthwork, and linear asset estimates.
              </p>
              <div className="geo-bento-mini-table" aria-hidden="true">
                <div>
                  <span>Earthwork (cut / fill)</span>
                  <strong>Auto-computed</strong>
                </div>
                <div>
                  <span>Structural concrete &amp; steel</span>
                  <strong>Preliminary BOQ</strong>
                </div>
              </div>
            </article>
          </div>
        </section>

        <section id="faq" className="geo-faq-section">
          <div className="geo-faq-layout">
            <div className="geo-faq-intro">
              <span className="geo-section-label">Design basis</span>
              <h2>Common questions.</h2>
              <p>Clear answers on terrain sources, engineering limits, and revision tracking.</p>
              <Link href={appEntryPath("/dashboard")} className="geo-secondary-link">
                Open workspace <ArrowUpRight size={15} />
              </Link>
            </div>

            <div className="geo-faq-cards">
              {FAQS.map(([question, answer], i) => {
                const isOpen = openFaq === i;
                return (
                  <div key={question} className="geo-faq-item" data-open={isOpen}>
                    <button
                      id={`faq-q-${i}`}
                      type="button"
                      aria-expanded={isOpen}
                      aria-controls={`faq-a-${i}`}
                      onClick={() => setOpenFaq(isOpen ? null : i)}
                    >
                      <span>{question}</span>
                      <span className="geo-faq-plus" aria-hidden="true">
                        <Plus size={16} />
                      </span>
                    </button>
                    <div id={`faq-a-${i}`} role="region" aria-labelledby={`faq-q-${i}`} className="geo-faq-body" hidden={!isOpen}>
                      <p>{answer}</p>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </section>

        <section className="geo-cta-section">
          <div className="geo-cta-box">
            <div>
              <h2>Start your next site study.</h2>
              <p>Create a project on real terrain and review preliminary 3D geometry and BOQ estimates in minutes.</p>
            </div>
            <div className="geo-cta-action">
              <Launch label="Launch StruvoCivil" />
              <span>Preliminary planning workspace</span>
            </div>
          </div>
        </section>
      </main>

      <footer className="geo-footer">
        <div className="geo-footer-top-row">
          <div className="geo-footer-brand">
            <a href="#top" aria-label="Back to StruvoCivil home">
              <BrandWordmark size="md" tone="light" />
            </a>
            <p>{BRAND_TAGLINE}</p>
          </div>
          <nav className="geo-footer-nav" aria-label="Footer">
            <a href="#platform">Platform</a>
            <a href="#faq">FAQ</a>
            <Link href={appEntryPath("/projects/new")}>Start a project</Link>
          </nav>
        </div>
        <div className="geo-footer-bottom-row">
          <span>© {new Date().getFullYear()} StruvoCivil</span>
          <span className="geo-footer-disclaimer">
            Preliminary planning &amp; BOQ estimation only — not certified engineering designs. Requires licensed engineer
            sign-off before construction.
          </span>
        </div>
      </footer>
    </div>
  );
}
