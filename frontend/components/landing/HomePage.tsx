"use client";

import Link from "next/link";
import Image from "next/image";
import dynamic from "next/dynamic";
import { Menu, Play, Plus, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { BRAND_TAGLINE } from "@/lib/brand";
import { appEntryPath, loginPath } from "@/lib/auth-routes";
import BrandWordmark from "./BrandWordmark";
import type { TerrainState } from "./EngineeringTerrain";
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
  { id: 1, name: "Bridge" },
  { id: 0, name: "Road" },
  { id: 2, name: "Pipeline" },
  { id: 3, name: "Dam" },
];

const SHOWCASE_VIEWS = [
  {
    id: 0,
    label: "Site & Longitudinal Profiles",
    image: "/media/xray-cutaway.png",
    isVideo: true,
  },
  {
    id: 1,
    label: "5-Layer 3D Workspace",
    image: "/media/xray-cutaway.png",
    isVideo: false,
  },
  {
    id: 2,
    label: "Live Preliminary BOQ",
    image: "/media/boq-estimate.png",
    isVideo: false,
  },
] as const;

const FIVE_TIERS = [
  { id: "subsurface", name: "Subsurface & Foundations", detail: "Piles, pile caps, footings & earthwork cut/fill" },
  { id: "core", name: "Primary Structural Core", detail: "Piers, columns, box-girders, beams & bracing" },
  { id: "rebar", name: "Internal Rebar & PT Ducts", detail: "X-Ray & Cutaway inspection without modifying model" },
  { id: "decks", name: "Decks & Slabs", detail: "Bridge decks, floor slabs & wearing courses" },
  { id: "envelope", name: "Outer Envelope", detail: "Parapets, barriers, facades & architectural cladding" },
];

const USE_CASES = [
  {
    role: "EPC & Bid / Tender Teams",
    body: "Turn early RFPs and corridor alignments into defensible 3D massing, cut/fill quantities, and preliminary cost ranges in hours instead of weeks.",
  },
  {
    role: "Civil & Structural Consultants",
    body: "Explore bridge, building, road, pipeline, and dam options on real site topography before investing weeks in detailed FEA and drafting.",
  },
  {
    role: "Project Planners & Quantity Surveyors",
    body: "Keep preliminary concrete, steel, rebar, and earthwork takeoffs directly synchronized with 3D model revisions and assumptions.",
  },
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
  [
    "Does Section & X-Ray modify the saved 3D model?",
    "No. Section cutaway planes, X-Ray concrete transparency, and the 5-tier layer toggles are non-destructive inspection tools that leave geometry and BOQ quantities unchanged.",
  ],
  [
    "How are preliminary BOQ quantities and rates calculated?",
    "Concrete, steel, rebar, and earthwork cut/fill quantities stay synchronized with your 3D geometry, and unit rates can be adjusted live in the Estimate view.",
  ],
  [
    "Which export formats are supported for downstream CAD and reporting?",
    "Export 3D models as GLB, engineering summaries as PDF reports, quantity schedules as CSV BOQ files, and site alignments as GeoJSON.",
  ],
  [
    "Who is StruvoCivil built for?",
    "EPC bid and tender teams, civil and structural consultants, and quantity surveyors evaluating early-stage feasibility before detailed FEA and drafting.",
  ],
];

function Launch({ small = false, label = "Launch StruvoCivil" }: { small?: boolean; label?: string }) {
  return (
    <Link href={appEntryPath("/projects/new")} className={`geo-launch ${small ? "geo-launch-small" : ""}`}>
      {label}
    </Link>
  );
}

export default function HomePage() {
  const root = useRef<HTMLDivElement>(null);
  const pointer = useRef({ x: 0, y: 0 });
  const modalRef = useRef<HTMLDivElement>(null);
  const [scrolled, setScrolled] = useState(false);
  const [compact, setCompact] = useState(false);
  const [pageHidden, setPageHidden] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [systemIndex, setSystemIndex] = useState(0);
  const [showcaseIndex, setShowcaseIndex] = useState(0);
  const [activeTier, setActiveTier] = useState(2);
  const [videoOpen, setVideoOpen] = useState(false);
  const [reduced, setReduced] = useState(false);
  const [openFaq, setOpenFaq] = useState<number | null>(0);

  useEffect(() => {
    // Browser history restores the page URL but can miss this nested scroller.
    const restoreSection = () => {
      const section = document.getElementById(window.location.hash.slice(1));
      if (section && root.current?.contains(section)) {
        section.scrollIntoView({ behavior: "instant" });
      }
    };
    restoreSection();
    window.addEventListener("popstate", restoreSection);
    return () => window.removeEventListener("popstate", restoreSection);
  }, []);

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
    const smoothstep = (edge0: number, edge1: number, x: number) => {
      const t = Math.min(1, Math.max(0, (x - edge0) / Math.max(1, edge1 - edge0)));
      return t * t * (3 - 2 * t);
    };
    const onScroll = () => {
      if (!container) return;
      const scrollTop = container.scrollTop;
      setScrolled(scrollTop > 16);
      const vh = container.clientHeight || window.innerHeight || 800;

      // Stage 1: Incoming fog cloud rolling over the canyon (peaks mid-scroll, then softens)
      const fogIn = smoothstep(vh * 0.16, vh * 0.52, scrollTop);
      const fogSettle = 1 - smoothstep(vh * 0.54, vh * 0.96, scrollTop) * 0.68;
      const fogOpacity = fogIn * fogSettle * 0.88;

      // Stage 2: Luminous liquid-glass blur settling over the 3D scene
      const glass = smoothstep(vh * 0.36, vh * 0.94, scrollTop);

      container.style.setProperty("--fog-opacity", fogOpacity.toFixed(3));
      container.style.setProperty("--fog-shift", `${((1 - fogIn) * 6).toFixed(2)}%`);
      container.style.setProperty("--canvas-blur", `${(glass * 12).toFixed(1)}px`);
      container.style.setProperty("--terrain-blur", `${(glass * 44).toFixed(1)}px`);
      container.style.setProperty("--terrain-sat", `${(100 + glass * 60).toFixed(0)}%`);
      container.style.setProperty("--terrain-bright", `${(100 + glass * 5).toFixed(1)}%`);
      container.style.setProperty("--glass-top", (glass * 0.66).toFixed(3));
      container.style.setProperty("--glass-bot", (glass * 0.78).toFixed(3));
      container.style.setProperty("--glass-sheen", (glass * 0.48).toFixed(3));
    };
    onScroll();
    container?.addEventListener("scroll", onScroll, { passive: true });

    return () => {
      media.removeEventListener("change", syncReduced);
      mobile.removeEventListener("change", syncMobile);
      document.removeEventListener("visibilitychange", syncVisibility);
      container?.removeEventListener("scroll", onScroll);
    };
  }, []);

  useEffect(() => {
    if (!videoOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setVideoOpen(false);
    };
    window.addEventListener("keydown", onKey);
    modalRef.current?.focus();
    return () => window.removeEventListener("keydown", onKey);
  }, [videoOpen]);

  const activeSystem = SYSTEMS[systemIndex];
  const activeShowcase = SHOWCASE_VIEWS[showcaseIndex];
  const sceneState: TerrainState = {
    stage: 5,
    progress: 1,
    storytelling: false,
    system: activeSystem.id,
    structuralView: true,
    topDown: false,
    terrain: true,
    contours: true,
    structure: true,
    alignment: true,
    hydrology: true,
    paused: compact || pageHidden,
    reduced,
    palette: "natural",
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
      <div className="geo-global-terrain" aria-hidden="true">
        <Terrain state={sceneState} pointer={pointer} />
        <div className="geo-fog-cloud" />
        <div className="geo-scroll-blur-veil" />
      </div>

      <header className={`geo-nav ${scrolled ? "geo-nav-solid" : ""}`}>
        <div className="geo-nav-inner">
          <Link href="#top" aria-label="StruvoCivil home">
            <BrandWordmark size="nav" tone="light" />
          </Link>

          <nav className="geo-nav-links" aria-label="Homepage">
            <Link href="#platform">Platform</Link>
            <Link href="#intelligence">Intelligence</Link>
            <Link href="#use-cases">Use cases</Link>
            <Link href="#faq">FAQ</Link>
          </nav>

          <div className="geo-nav-actions">
            <Link href={loginPath("/dashboard")} className="geo-nav-signin">
              Sign in
            </Link>
            <Launch small />
            <button
              type="button"
              className="geo-mobile-menu-btn"
              aria-label={mobileMenuOpen ? "Close navigation menu" : "Open navigation menu"}
              aria-expanded={mobileMenuOpen}
              onClick={() => setMobileMenuOpen((v) => !v)}
            >
              {mobileMenuOpen ? <X size={18} /> : <Menu size={18} />}
            </button>
          </div>
        </div>

        {mobileMenuOpen && (
          <nav className="geo-mobile-drawer" aria-label="Mobile navigation">
            <Link href="#platform" onClick={() => setMobileMenuOpen(false)}>Platform</Link>
            <Link href="#intelligence" onClick={() => setMobileMenuOpen(false)}>Intelligence</Link>
            <Link href="#use-cases" onClick={() => setMobileMenuOpen(false)}>Use cases</Link>
            <Link href="#faq" onClick={() => setMobileMenuOpen(false)}>FAQ</Link>
            <Link href={loginPath("/dashboard")} onClick={() => setMobileMenuOpen(false)}>Sign in</Link>
          </nav>
        )}
      </header>

      <main>
        <section id="top" className="geo-hero-section">
          <div className="geo-hero-left-blur" aria-hidden="true" />
          <div className="geo-hero-inner">
            <div className="geo-hero-copy">
              <h1>
                Design civil infrastructure on <em>real terrain.</em>
              </h1>
              <p className="geo-hero-sub">
                Model roads, bridges, pipelines, and dams in 3D, inspect longitudinal profiles, and generate preliminary
                BOQ cost estimates in one workspace.
              </p>
              <div className="geo-hero-actions">
                <Launch />
                <button
                  type="button"
                  className="geo-walkthrough-trigger"
                  onClick={() => setVideoOpen(true)}
                >
                  <Play size={14} aria-hidden="true" />
                  <span>Walkthrough</span>
                </button>
              </div>
            </div>

            <div className="geo-hero-stage" aria-label="Interactive terrain preview">
              <div className="geo-hero-dock" aria-label="3D terrain controls">
                <div className="geo-system-pills" role="tablist" aria-label="Infrastructure system">
                  {SYSTEMS.map((sys, idx) => (
                    <button
                      key={sys.name}
                      id={`system-tab-${idx}`}
                      type="button"
                      role="tab"
                      aria-selected={idx === systemIndex}
                      onClick={() => setSystemIndex(idx)}
                    >
                      {sys.name}
                    </button>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </section>

        <div className="geo-canvas-flow">
          <section id="platform" className="geo-showcase-section">
            <div className="geo-platform-viewport">
              <div className="geo-section-header">
                <h2>From terrain context to preliminary BOQ.</h2>
                <p>Everything needed to evaluate alignments, clearances, and quantities before detailed design.</p>
              </div>

              <div className="geo-platform-split">
                <div
                  className="geo-platform-bullets"
                  role="tablist"
                  aria-label="Platform capabilities"
                  onKeyDown={(e) => {
                    if (e.key !== "ArrowDown" && e.key !== "ArrowUp" && e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
                    e.preventDefault();
                    const next =
                      e.key === "ArrowDown" || e.key === "ArrowRight"
                        ? (showcaseIndex + 1) % 3
                        : (showcaseIndex + 2) % 3;
                    setShowcaseIndex(next);
                    document.getElementById(`platform-tab-${next}`)?.focus();
                  }}
                >
                  {SHOWCASE_VIEWS.map((item) => (
                    <button
                      key={item.id}
                      id={`platform-tab-${item.id}`}
                      type="button"
                      role="tab"
                      tabIndex={showcaseIndex === item.id ? 0 : -1}
                      aria-selected={showcaseIndex === item.id}
                      aria-controls={`platform-panel-${item.id}`}
                      className="geo-platform-bullet"
                      onClick={() => setShowcaseIndex(item.id)}
                    >
                      <span className="geo-bullet-dot" aria-hidden="true" />
                      <span>{item.label}</span>
                    </button>
                  ))}
                </div>

                <div
                  id={`platform-panel-${activeShowcase.id}`}
                  role="tabpanel"
                  aria-labelledby={`platform-tab-${activeShowcase.id}`}
                  className="geo-showcase-frame"
                >
                  <div className="geo-showcase-media">
                    {activeShowcase.isVideo && !reduced ? (
                      <video
                        className="geo-showcase-video"
                        src="/media/struvocivil-walkthrough.webm"
                        poster="/media/xray-cutaway.png"
                        autoPlay
                        loop
                        muted
                        playsInline
                      />
                    ) : (
                      <Image
                        className="geo-showcase-img"
                        src={activeShowcase.image}
                        alt={activeShowcase.label}
                        width={1280}
                        height={720}
                        unoptimized
                      />
                    )}
                  </div>
                </div>
              </div>
            </div>
          </section>

          <section
            id="intelligence"
            className="geo-spotlight-section"
            aria-label="Think-First Site Intelligence and 5-Layer X-Ray"
          >
            <div className="geo-spotlight-grid">
              <div className="geo-spotlight-copy">
                <h2>Think-First Site Intelligence &amp; 5-Layer X-Ray</h2>

                <div className="geo-tier-list" role="list" aria-label="5-Tier Structural Inspection">
                  {FIVE_TIERS.map((tier, idx) => (
                    <button
                      key={tier.id}
                      type="button"
                      className={`geo-tier-item ${activeTier === idx ? "is-active" : ""}`}
                      onClick={() => setActiveTier(idx)}
                    >
                      <div>
                        <strong>{tier.name}</strong>
                        <span>{tier.detail}</span>
                      </div>
                    </button>
                  ))}
                </div>
              </div>

              <div className="geo-spotlight-visual">
                <Image
                  src="/media/xray-cutaway.png"
                  alt="5-Layer X-Ray and Section Cutaway inside the StruvoCivil 3D workspace"
                  className="geo-spotlight-img"
                  width={1280}
                  height={720}
                  unoptimized
                />
              </div>
            </div>
          </section>

          <section id="use-cases" className="geo-usecases-section">
            <div className="geo-section-header">
              <h2>Built for civil infrastructure teams.</h2>
              <p>Fast, transparent pre-design feasibility without replacing detailed engineering software.</p>
            </div>

            <div className="geo-usecases-grid">
              {USE_CASES.map((item) => (
                <article key={item.role} className="geo-usecase-card">
                  <h3>{item.role}</h3>
                  <p>{item.body}</p>
                </article>
              ))}
            </div>
          </section>

          <section id="faq" className="geo-faq-section">
            <div className="geo-faq-layout">
              <div className="geo-faq-intro">
                <h2>Frequently Asked Questions</h2>
                <p>Clear answers on terrain sources, engineering limits, and revision tracking.</p>

                <div className="geo-faq-meta">
                  <div>
                    <span>Standard exports</span>
                    <strong>3D GLB · PDF Report · CSV BOQ · GeoJSON</strong>
                  </div>
                  <div>
                    <span>Survey &amp; datum</span>
                    <strong>Configured elevation · Custom CRS import</strong>
                  </div>
                  <div>
                    <span>Engineering scope</span>
                    <strong>Conceptual planning &amp; preliminary BOQ</strong>
                  </div>
                </div>

                <div className="geo-faq-actions">
                  <Launch small label="Launch StruvoCivil" />
                  <button type="button" className="geo-walkthrough-trigger" onClick={() => setVideoOpen(true)}>
                    <Play size={14} aria-hidden="true" />
                    <span>Walkthrough</span>
                  </button>
                </div>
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
        </div>
      </main>

      <footer className="geo-footer">
        <div className="geo-footer-grid">
          <div className="geo-footer-brand">
            <Link href="#top" aria-label="Back to StruvoCivil home">
              <BrandWordmark size="md" tone="light" />
            </Link>
            <p>{BRAND_TAGLINE}</p>
            <p className="geo-footer-sub">
              Conceptual 3D infrastructure modeling, site relief analysis, and preliminary BOQ estimation on real terrain.
            </p>
          </div>

          <div className="geo-footer-col">
            <h3>Navigation</h3>
            <nav aria-label="Footer navigation">
              <Link href="#platform">Platform</Link>
              <Link href="#use-cases">Use cases</Link>
              <Link href="#intelligence">Intelligence</Link>
              <Link href="#faq">FAQ</Link>
            </nav>
          </div>

          <div className="geo-footer-col">
            <h3>Infrastructure</h3>
            <ul>
              <li>Cable-Stayed &amp; Box-Girder Bridges</li>
              <li>Highways &amp; Cut-Fill Corridors</li>
              <li>Transmission Pipelines &amp; Trusses</li>
              <li>Arch-Gravity Dams &amp; Spillways</li>
            </ul>
          </div>

          <div className="geo-footer-col">
            <h3>Workspace</h3>
            <nav aria-label="Workspace links">
              <Link href={appEntryPath("/projects/new")}>Launch StruvoCivil</Link>
              <Link href={loginPath("/dashboard")}>Sign in</Link>
              <button type="button" className="geo-footer-link-btn" onClick={() => setVideoOpen(true)}>
                Walkthrough
              </button>
              <Link href="/privacy">Privacy</Link>
            </nav>
          </div>
        </div>

        <div className="geo-footer-bottom-row">
          <span>© {new Date().getFullYear()} StruvoCivil</span>
          <span className="geo-footer-disclaimer">
            Preliminary planning &amp; BOQ estimation only. Not certified engineering designs. Requires licensed engineer
            sign-off before construction.
          </span>
        </div>
      </footer>

      {videoOpen && (
        <div
          className="geo-video-modal-backdrop"
          role="dialog"
          aria-modal="true"
          aria-label="StruvoCivil product walkthrough"
          onClick={() => setVideoOpen(false)}
        >
          <div
            ref={modalRef}
            tabIndex={-1}
            className="geo-video-modal"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="geo-video-modal-head">
              <div>
                <strong>StruvoCivil Product Walkthrough</strong>
                <span>3D Terrain · Think-First Brief · Section &amp; X-Ray · Synchronized BOQ</span>
              </div>
              <button
                type="button"
                aria-label="Close walkthrough video"
                className="geo-video-modal-close"
                onClick={() => setVideoOpen(false)}
              >
                <X size={18} />
              </button>
            </div>
            <video
              className="geo-video-modal-player"
              src="/media/struvocivil-walkthrough.webm"
              poster="/media/xray-cutaway.png"
              controls
              autoPlay
              playsInline
            />
          </div>
        </div>
      )}
    </div>
  );
}
