"use client";

import Link from "next/link";
import dynamic from "next/dynamic";
import { Download, Menu, Play, Plus, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { appEntryPath, loginPath } from "@/lib/auth-routes";
import BrandWordmark from "./BrandWordmark";
import FeaturesBento from "./FeaturesBento";
import HowItWorksFlow from "./HowItWorksFlow";
import PublicSiteFooter, { resolveSystemIdFromSlug } from "./PublicSiteFooter";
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
            stroke="#2b7a75"
            strokeOpacity=".28"
          />
        ))}
      </svg>
    </div>
  ),
});

export type AssetSystemId = 1 | 0 | 2 | 3 | 4;

const SYSTEMS: {
  id: AssetSystemId;
  name: string;
  structureSummary: string;
}[] = [
  {
    id: 1,
    name: "Bridge",
    structureSummary: "Twin-cell PT box-girder, A/H concrete pylons & 6-pile cofferdams",
  },
  {
    id: 0,
    name: "Road",
    structureSummary: "Twin parabolic RC box-arch ribs, precast I-girders & MSE walls",
  },
  {
    id: 2,
    name: "Pipeline",
    structureSummary: "Twin DN-1800 steel mains, 3D Warren truss & A-frame portals",
  },
  {
    id: 3,
    name: "Dam",
    structureSummary: "Double-curvature arch-gravity monoliths, galleries & steel penstock",
  },
  {
    id: 4,
    name: "Building",
    structureSummary: "Coupled RC shear-wall core, moment girders, PT slabs & caissons",
  },
];

const LAST_MODEL_KEY = "struvocivil.home.model";

const FIVE_TIERS = [
  { id: 0, name: "Subsurface & Foundations", detail: "Cofferdams, 6-pile caps, helical cages, starter dowels & cut/fill" },
  { id: 2, name: "Internal Rebar & PT Ducts", detail: "Hollow diaphragms, 3D rebar cages, galleries & draped PT tendons" },
  { id: 1, name: "Primary Structural Core", detail: "Pylons, arch ribs, pot bearings, moment girders & monoliths" },
  { id: 4, name: "Outer Envelope", detail: "Stay cables, trusses, Tainter gates, louvers & solar canopies" },
  { id: 3, name: "Decks & Slabs", detail: "Box-girders, I-girders, PT drop-panel slabs & wearing courses" },
];

const INSPECTION_LABELS = [...FIVE_TIERS.map(({ name }) => name), "5-Layer 3D Workspace"];
const WORKSPACE_TAB = FIVE_TIERS.length;

const FAQS = [
  [
    "What terrain and survey data can I use?",
    "Start with configured elevation sources or import your own survey data with its coordinate reference system and vertical datum.",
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
    "Export 3D models as GLB, engineering summaries as PDF reports, quantity schedules as CSV BOQ files, site alignments as GeoJSON, plus STEP and IFC4 coordination models.",
  ],
  [
    "Who is StruvoCivil built for?",
    "Project owners, EPC bid and tender teams, civil and structural consultants, and quantity surveyors evaluating early-stage feasibility before detailed FEA and drafting.",
  ],
];

function Launch({ small = false, label = "Launch StruvoCivil" }: { small?: boolean; label?: string }) {
  return (
    <Link href={appEntryPath("/dashboard")} className={`geo-launch ${small ? "geo-launch-small" : ""}`}>
      {label}
    </Link>
  );
}

function WindowsDownload({ onClick }: { onClick?: () => void }) {
  // Only local previews have an installer until public hosting is configured.
  if (process.env.NODE_ENV === "production") return null;
  return (
    <Link className="geo-windows-download" href={loginPath("/download/windows")} onClick={onClick}>
      <Download size={17} aria-hidden="true" />
      Download for Windows
    </Link>
  );
}

export default function HomePage() {
  const root = useRef<HTMLDivElement>(null);
  const intelligenceRef = useRef<HTMLElement>(null);
  const stickyRef = useRef<HTMLDivElement>(null);
  const howStickyRef = useRef<HTMLDivElement>(null);
  const faqRef = useRef<HTMLElement>(null);
  const stageEndRef = useRef<HTMLElement>(null);
  const lastScrollTierRef = useRef<number | null>(null);
  const lastHowStepRef = useRef<number | null>(null);
  const pointer = useRef({ x: 0, y: 0 });
  const modalRef = useRef<HTMLDivElement>(null);
  const mobileMenuBtnRef = useRef<HTMLButtonElement>(null);
  const [scrolled, setScrolled] = useState(false);
  const [stagePast, setStagePast] = useState(false);
  const [faqReached, setFaqReached] = useState(false);
  const [compact, setCompact] = useState(false);
  const [howScrollDriven, setHowScrollDriven] = useState(false);
  const [howStep, setHowStep] = useState(0);
  const [pageHidden, setPageHidden] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const initialModel = useRef<number | null>(null);
  const [systemIndex, setSystemIndex] = useState(0);
  const [sceneReady, setSceneReady] = useState(false);
  const [activeTier, setActiveTier] = useState<number | null>(null);
  const [videoOpen, setVideoOpen] = useState(false);
  const [reduced, setReduced] = useState(false);
  const [openFaq, setOpenFaq] = useState<number | null>(0);

  useEffect(() => {
    const restoreSection = () => {
      const section = document.getElementById(window.location.hash.slice(1));
      if (section && root.current?.contains(section)) {
        section.scrollIntoView({ behavior: "instant" });
      }
    };
    const params = new URLSearchParams(window.location.search);
    const requestedSystemId = resolveSystemIdFromSlug(params.get("system"));
    const requestedSystemIndex =
      requestedSystemId === null
        ? -1
        : SYSTEMS.findIndex((system) => system.id === requestedSystemId);
    const openWalkthrough = params.get("walkthrough") === "1";
    const reload = (performance.getEntriesByType?.("navigation")[0] as PerformanceNavigationTiming | undefined)?.type === "reload";
    if (requestedSystemIndex >= 0) {
      initialModel.current = requestedSystemIndex;
      root.current?.scrollTo?.({ top: 0, behavior: "instant" });
    } else if (reload) {
      if (initialModel.current === null) {
        let previous = 0;
        try {
          const stored = Number(sessionStorage.getItem(LAST_MODEL_KEY));
          if (Number.isInteger(stored) && stored >= 0 && stored < SYSTEMS.length) previous = stored;
        } catch {
          // The preview still works when browser storage is unavailable.
        }
        const candidate = Math.floor(Math.random() * (SYSTEMS.length - 1));
        initialModel.current = candidate >= previous ? candidate + 1 : candidate;
      }
      if (window.location.hash && window.location.hash !== "#top") {
        window.history.replaceState(window.history.state, "", "#top");
      }
      root.current?.scrollTo?.({ top: 0, behavior: "instant" });
    } else {
      restoreSection();
    }
    if (initialModel.current !== null) setSystemIndex(initialModel.current);
    if (openWalkthrough) setVideoOpen(true);
    setSceneReady(true);
    window.addEventListener("popstate", restoreSection);
    return () => window.removeEventListener("popstate", restoreSection);
  }, []);

  useEffect(() => {
    if (!sceneReady) return;
    try {
      sessionStorage.setItem(LAST_MODEL_KEY, String(systemIndex));
    } catch {
      // Model selection does not depend on browser storage.
    }
  }, [sceneReady, systemIndex]);

  useEffect(() => {
    const media = window.matchMedia("(prefers-reduced-motion: reduce)");
    const syncReduced = () => setReduced(media.matches);
    syncReduced();
    media.addEventListener("change", syncReduced);

    const mobile = window.matchMedia("(max-width: 760px)");
    const syncMobile = () => setCompact(mobile.matches);
    syncMobile();
    mobile.addEventListener("change", syncMobile);
    const staticLayout = window.matchMedia("(max-width: 960px), (max-height: 680px)");
    const syncHowScroll = () => setHowScrollDriven(!staticLayout.matches && !media.matches);
    syncHowScroll();

    const syncVisibility = () => setPageHidden(document.hidden);
    syncVisibility();
    document.addEventListener("visibilitychange", syncVisibility);

    const container = root.current;
    let scrollFrame: number | null = null;
    const measureSections = () => {
      if (!container) return null;
      const scrollTop = container.scrollTop;
      const vh = container.clientHeight || window.innerHeight || 800;
      const containerRectTop = container.getBoundingClientRect().top;
      const intelRect = intelligenceRef.current?.getBoundingClientRect();
      const hasIntelLayout = intelRect && intelRect.height > 0;
      const intelTop = hasIntelLayout ? intelRect.top - containerRectTop + scrollTop : vh * 0.92;
      const intelBottom = intelTop + (hasIntelLayout ? intelRect.height : vh * 3.15);
      const faqRect = stageEndRef.current?.getBoundingClientRect();
      const hasHowLayout = Boolean(faqRect && faqRect.height > 0);
      const faqTop = hasHowLayout && faqRect ? faqRect.top - containerRectTop + scrollTop : intelBottom;
      const howBottom = faqTop + (hasHowLayout && faqRect ? faqRect.height : 0);
      const stickyHeight = stickyRef.current?.offsetHeight || vh - 64;
      const howStickyHeight = howStickyRef.current?.offsetHeight || vh - 64;
      return { vh, intelTop, intelBottom, faqTop, howBottom, hasHowLayout, stickyHeight, howStickyHeight };
    };
    let sections = measureSections();

    const updateScroll = () => {
      if (!container || !sections) return;
      const { vh, intelTop, intelBottom, faqTop, howBottom, hasHowLayout, stickyHeight, howStickyHeight } = sections;
      const scrollTop = container.scrollTop;
      const intelStart = intelTop - 72;
      // Hold the first step through small reverse scrolls at the sticky boundary.
      const intelExit = intelStart - 64;
      const autoAdvance = !staticLayout.matches && !media.matches;
      const pastWalkthrough = scrollTop >= faqTop - 72;
      const containerRect = container.getBoundingClientRect();
      const footerEl = container.querySelector("footer");
      const footerRect = footerEl?.getBoundingClientRect();
      const faqElRect = faqRef.current?.getBoundingClientRect();
      const footerOrFaqVisible =
        Boolean(footerRect && footerRect.height > 0 && footerRect.top < containerRect.bottom) ||
        Boolean(faqElRect && faqElRect.height > 0 && faqElRect.top < containerRect.bottom);
      setScrolled(scrollTop > 16);
      setStagePast(pastWalkthrough);
      setFaqReached(scrollTop + vh >= faqTop || footerOrFaqVisible);

      if (scrollTop < intelTop - vh * 0.48 || pastWalkthrough ||
          (scrollTop < intelExit && lastScrollTierRef.current !== null)) {
        lastScrollTierRef.current = null;
        setActiveTier(null);
      } else if (autoAdvance && (scrollTop >= intelStart || lastScrollTierRef.current !== null)) {
        // Give the assembled deck and the workspace their own steps before the panel unpins.
        const stickyTravel = Math.max(1, intelBottom - stickyHeight - 64 - intelStart);
        const progress = Math.max(0, scrollTop - intelStart) / stickyTravel;
        const scrollTier = Math.min(WORKSPACE_TAB, Math.floor(progress * INSPECTION_LABELS.length));
        if (lastScrollTierRef.current !== scrollTier) {
          lastScrollTierRef.current = scrollTier;
          setActiveTier(scrollTier);
        }
      }

      if (autoAdvance && hasHowLayout) {
        const howStart = faqTop - 64;
        const howEnd = howBottom - 64;
        const howTravel = Math.max(1, howBottom - howStickyHeight - 64 - howStart);
        if (scrollTop < howStart) {
          if (lastHowStepRef.current !== 0) {
            lastHowStepRef.current = 0;
            setHowStep(0);
          }
        } else if (scrollTop > howEnd) {
          if (lastHowStepRef.current !== 2) {
            lastHowStepRef.current = 2;
            setHowStep(2);
          }
        } else {
          const howProgress = Math.max(0, scrollTop - howStart) / howTravel;
          const nextHowStep = Math.min(2, Math.floor(howProgress * 3));
          if (lastHowStepRef.current !== nextHowStep) {
            lastHowStepRef.current = nextHowStep;
            setHowStep(nextHowStep);
          }
        }
      }
    };
    const onScroll = () => {
      if (scrollFrame !== null) return;
      scrollFrame = window.requestAnimationFrame(() => {
        scrollFrame = null;
        updateScroll();
      });
    };
    const onLayoutChange = () => {
      sections = measureSections();
      onScroll();
    };
    const onMotionLayoutChange = () => {
      if (lastScrollTierRef.current !== null) {
        lastScrollTierRef.current = null;
        setActiveTier(null);
      }
      lastHowStepRef.current = null;
      syncHowScroll();
      onLayoutChange();
    };
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(onLayoutChange);
    const footerEl = container?.querySelector("footer") ?? null;
    for (const element of [container, intelligenceRef.current, stickyRef.current, stageEndRef.current, howStickyRef.current, faqRef.current, footerEl, container?.querySelector("#top")]) {
      if (element) observer?.observe(element);
    }
    const intersectionObserver =
      typeof IntersectionObserver === "undefined" || !container
        ? null
        : new IntersectionObserver(() => {
            sections = measureSections();
            updateScroll();
          }, { root: container, threshold: 0 });
    for (const element of [stageEndRef.current, faqRef.current, footerEl]) {
      if (element) intersectionObserver?.observe(element);
    }
    updateScroll();
    staticLayout.addEventListener("change", onMotionLayoutChange);
    media.addEventListener("change", onMotionLayoutChange);
    window.addEventListener("resize", onLayoutChange);
    container?.addEventListener("scroll", onScroll, { passive: true });

    return () => {
      media.removeEventListener("change", syncReduced);
      media.removeEventListener("change", onMotionLayoutChange);
      staticLayout.removeEventListener("change", onMotionLayoutChange);
      mobile.removeEventListener("change", syncMobile);
      document.removeEventListener("visibilitychange", syncVisibility);
      container?.removeEventListener("scroll", onScroll);
      window.removeEventListener("resize", onLayoutChange);
      observer?.disconnect();
      intersectionObserver?.disconnect();
      if (scrollFrame !== null) window.cancelAnimationFrame(scrollFrame);
    };
  }, []);

  useEffect(() => {
    const drawerMedia = window.matchMedia("(max-width: 960px)");
    const onDrawerMediaChange = () => {
      if (!drawerMedia.matches) setMobileMenuOpen(false);
    };
    drawerMedia.addEventListener("change", onDrawerMediaChange);
    return () => drawerMedia.removeEventListener("change", onDrawerMediaChange);
  }, []);

  useEffect(() => {
    if (!mobileMenuOpen) return;

    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";

    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      event.preventDefault();
      event.stopImmediatePropagation();
      setMobileMenuOpen(false);
      mobileMenuBtnRef.current?.focus();
    };

    window.addEventListener("keydown", onKeyDown, true);
    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener("keydown", onKeyDown, true);
    };
  }, [mobileMenuOpen]);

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
  const selectedInspection = activeTier ?? 0;
  const showingWorkspace = activeTier === WORKSPACE_TAB;
  const assembledTiers = activeTier !== null && !showingWorkspace
    ? FIVE_TIERS.slice(0, activeTier + 1).map(({ id }) => id)
    : undefined;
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
    layerSpread: showingWorkspace ? 1 : 0,
    activeTier: activeTier === null ? null : FIVE_TIERS[activeTier]?.id ?? null,
    assembledTiers,
    workspaceOverview: showingWorkspace,
    paused: compact || pageHidden || stagePast,
    reduced,
    palette: "natural",
    finish: "concrete",
  };

  const closeMobileMenu = () => setMobileMenuOpen(false);

  const dismissMobileMenu = () => {
    setMobileMenuOpen(false);
    mobileMenuBtnRef.current?.focus();
  };

  return (
    <div
      ref={root}
      className="geo-home"
      data-motion-paused={reduced}
    >
      <div className="geo-global-terrain" aria-hidden="true">
        {sceneReady && <Terrain state={sceneState} pointer={pointer} />}
      </div>

      <header className={`geo-nav ${scrolled ? "geo-nav-solid" : ""}`}>
        <div className="geo-nav-inner">
          <Link
            href="#top"
            aria-label="StruvoCivil home"
            onClick={(event) => {
              event.preventDefault();
              setActiveTier(null);
              setMobileMenuOpen(false);
              root.current?.scrollTo?.({ top: 0, behavior: reduced ? "instant" : "smooth" });
            }}
          >
            <BrandWordmark variant="horizontal" size="nav" className="w-[172px] sm:w-[206px]" animate="enter" decorative />
          </Link>

          <nav className="geo-nav-links" aria-label="Homepage">
            <Link href="#intelligence">Layers</Link>
            <Link href="#how-it-works">How it works</Link>
            <Link href="#features">Features</Link>
            <Link href="#faq">FAQ</Link>
            <Link href="/about">About</Link>
          </nav>

          <div className="geo-nav-actions">
            <Link href={loginPath("/dashboard")} className="geo-nav-signin">
              Sign in
            </Link>
            <WindowsDownload />
            <button
              ref={mobileMenuBtnRef}
              type="button"
              className="geo-mobile-menu-btn"
              aria-label={mobileMenuOpen ? "Close navigation menu" : "Open navigation menu"}
              aria-expanded={mobileMenuOpen}
              aria-controls="geo-mobile-drawer"
              onClick={() => setMobileMenuOpen((v) => !v)}
            >
              {mobileMenuOpen ? <X size={18} /> : <Menu size={18} />}
            </button>
          </div>
        </div>

        {mobileMenuOpen && (
          <nav id="geo-mobile-drawer" className="geo-mobile-drawer" aria-label="Mobile navigation">
            <Link href="#intelligence" onClick={closeMobileMenu}>Layers</Link>
            <Link href="#how-it-works" onClick={closeMobileMenu}>How it works</Link>
            <Link href="#features" onClick={closeMobileMenu}>Features</Link>
            <Link href="#faq" onClick={closeMobileMenu}>FAQ</Link>
            <Link href="/walkthrough" onClick={closeMobileMenu}>Walkthrough</Link>
            <Link href="/about" onClick={closeMobileMenu}>About</Link>
            <Link href="/help-center" onClick={closeMobileMenu}>Help</Link>
            <Link href="/privacy" onClick={closeMobileMenu}>Privacy</Link>
            <Link href={loginPath("/dashboard")} onClick={closeMobileMenu}>Sign in</Link>
            <WindowsDownload onClick={closeMobileMenu} />
          </nav>
        )}
      </header>

      {mobileMenuOpen && (
        <button
          type="button"
          className="geo-mobile-backdrop"
          aria-label="Dismiss navigation menu"
          tabIndex={-1}
          onClick={dismissMobileMenu}
        />
      )}

      <main>
        <section id="top" className="geo-hero-section">
          <div className="geo-hero-left-blur" aria-hidden="true" />
          <div className="geo-hero-inner">
            <div className="geo-hero-copy">
              <h1>
                Design civil infrastructure on <em>real terrain.</em>
              </h1>
              <p className="geo-hero-sub">
                Every structure begins with the ground beneath it. Design on real terrain, inspect every layer, and
                estimate with confidence.
              </p>
              <div className="geo-hero-actions">
                <Link href={appEntryPath("/dashboard")} className="geo-launch geo-hero-mobile-launch">
                  Launch StruvoCivil
                </Link>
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

          </div>
        </section>

        <div className="geo-canvas-flow">
          <section
            id="intelligence"
            ref={intelligenceRef}
            className="geo-spotlight-section geo-intelligence-scroll-section"
            aria-labelledby="intelligence-heading"
          >
            <div ref={stickyRef} className="geo-intelligence-sticky">
              <div className="geo-spotlight-left-blur" aria-hidden="true" />
              <div className="geo-spotlight-grid">
                <div className="geo-spotlight-copy">
                  <h2 id="intelligence-heading">Built layer by layer</h2>

                  <div
                    className="geo-platform-bullets"
                    role="tablist"
                    aria-label="5-layer structural inspection"
                    aria-orientation="vertical"
                    onKeyDown={(event) => {
                      const count = INSPECTION_LABELS.length;
                      const next = event.key === "Home" ? 0
                        : event.key === "End" ? count - 1
                        : event.key === "ArrowDown" ? (selectedInspection + 1) % count
                        : event.key === "ArrowUp" ? (selectedInspection + count - 1) % count
                        : null;
                      if (next === null) return;
                      event.preventDefault();
                      setActiveTier(next);
                      document.getElementById(`inspection-tab-${next}`)?.focus({ preventScroll: true });
                    }}
                  >
                    {INSPECTION_LABELS.map((label, index) => (
                      <button
                        key={label}
                        id={`inspection-tab-${index}`}
                        type="button"
                        role="tab"
                        aria-selected={selectedInspection === index}
                        aria-controls="inspection-panel"
                        tabIndex={selectedInspection === index ? 0 : -1}
                        className="geo-platform-bullet"
                        onClick={() => setActiveTier(index)}
                      >
                        <span className="geo-bullet-dot" aria-hidden="true" />
                        <span>{label}</span>
                      </button>
                    ))}
                  </div>

                  <div id="inspection-panel" role="tabpanel" aria-labelledby={`inspection-tab-${selectedInspection}`} className="geo-platform-ledger">
                    {selectedInspection === WORKSPACE_TAB ? (
                      <>
                        <div className="geo-platform-ledger-row">
                          <span>Active 3D BIM workspace</span>
                          <strong>{activeSystem.structureSummary}</strong>
                        </div>
                        <div className="geo-platform-ledger-row">
                          <span>Non-destructive inspection</span>
                          <strong>Exploded layers · Section cutaway &amp; X-Ray</strong>
                        </div>
                        <div className="geo-platform-ledger-row">
                          <span>Export formats</span>
                          <strong>GLB · PDF · CSV · GeoJSON · STEP · IFC4</strong>
                        </div>
                      </>
                    ) : (
                      <div className="geo-platform-ledger-row">
                        <span>Layer components</span>
                        <strong>{FIVE_TIERS[selectedInspection].detail}</strong>
                      </div>
                    )}
                  </div>
                </div>

              </div>
            </div>
          </section>

          <section id="how-it-works" ref={stageEndRef} className="geo-lp-section geo-lp-first geo-hiw-scroll-section" aria-labelledby="how-heading">
            <div ref={howStickyRef} className="geo-hiw-sticky">
              <div className="geo-lp-inner">
                <HowItWorksFlow
                  reduced={reduced}
                  scrollDriven={howScrollDriven}
                  activeStep={howStep}
                  onStepSelect={(nextStep) => {
                    setHowStep(nextStep);
                    lastHowStepRef.current = nextStep;
                  }}
                />
              </div>
            </div>
          </section>

          <section id="features" className="geo-lp-section geo-lp-alt" aria-labelledby="features-heading">
            <div className="geo-lp-inner">
              <FeaturesBento />
            </div>
          </section>

          <section id="faq" ref={faqRef} className="geo-faq-section" aria-labelledby="faq-heading">
            <div className="geo-faq-layout">
              <div className="geo-faq-intro">
                <h2 id="faq-heading">Frequently Asked Questions</h2>
                <p>Clear answers on terrain sources, non-destructive inspection, exports, and revisions.</p>

                <div className="geo-faq-meta">
                  <div>
                    <span>Export formats</span>
                    <strong>GLB · PDF · CSV · GeoJSON · STEP · IFC4</strong>
                  </div>
                  <div>
                    <span>Survey &amp; datum</span>
                    <strong>Configured elevation · Custom CRS &amp; datum import</strong>
                  </div>
                  <div>
                    <span>3D workspace</span>
                    <strong>5-layer modeling · Section &amp; X-Ray · Live BOQ</strong>
                  </div>
                </div>

                <div className="geo-faq-actions">
                  <Launch small label="Launch StruvoCivil" />
                  <Link href="/help-center" className="geo-walkthrough-trigger">
                    <span>Help &amp; guides</span>
                  </Link>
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

        <div className="geo-model-dock" hidden={videoOpen || faqReached}>
        <div
          className="geo-system-pills"
          role="tablist"
          aria-label="Infrastructure system"
          onKeyDown={(event) => {
            const offset = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
            if (offset === 0 && event.key !== "Home" && event.key !== "End") return;
            event.preventDefault();
            const next = event.key === "Home" ? 0 : event.key === "End" ? SYSTEMS.length - 1 :
              (systemIndex + offset + SYSTEMS.length) % SYSTEMS.length;
            setSystemIndex(next);
            event.currentTarget.querySelectorAll("button")[next]?.focus();
          }}
        >
          {SYSTEMS.map((system, index) => (
            <button
              key={system.id}
              type="button"
              role="tab"
              aria-selected={index === systemIndex}
              tabIndex={index === systemIndex ? 0 : -1}
              onClick={() => setSystemIndex(index)}
            >
              {system.name}
            </button>
          ))}
        </div>
      </div>

      <PublicSiteFooter
        isHome
        onBackToTop={() => {
          setActiveTier(null);
          root.current?.scrollTo?.({ top: 0, behavior: reduced ? "instant" : "smooth" });
        }}
        onWalkthrough={() => setVideoOpen(true)}
      />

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
              <div className="geo-video-modal-actions">
                <Link
                  href="/walkthrough"
                  className="geo-video-modal-link"
                  onClick={() => setVideoOpen(false)}
                >
                  Full walkthrough page →
                </Link>
                <button
                  type="button"
                  aria-label="Close walkthrough video"
                  className="geo-video-modal-close"
                  onClick={() => setVideoOpen(false)}
                >
                  <X size={18} strokeWidth={1.85} aria-hidden="true" />
                </button>
              </div>
            </div>
            <video
              className="geo-video-modal-player"
              src="/media/struvocivil-walkthrough.webm"
              poster="/media/walkthrough-poster.png"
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
