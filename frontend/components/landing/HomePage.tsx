"use client";

import Link from "next/link";
import dynamic from "next/dynamic";
import { Menu, Play, Plus, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import BrandLogo from "@/components/brand/BrandLogo";
import { appEntryPath, loginPath } from "@/lib/auth-routes";
import BrandWordmark from "./BrandWordmark";
import type { PlatformCameraMode, TerrainState } from "./EngineeringTerrain";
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
  spec: string;
  boq: string;
  datum: string;
  clearance: string;
  structureSummary: string;
  concreteSteel: string;
  earthwork: string;
}[] = [
  {
    id: 1,
    name: "Bridge",
    spec: "SPAN 240m · EL +142.5m · Box-Girder & 6-Pile X-Ray",
    boq: "15.80 Cr INR",
    datum: "0+000 to 0+360 · Main Span 240m · Crest EL +142.5m",
    clearance: "52.8m valley clearance · 1.6% parabolic vertical grade",
    structureSummary: "Twin-cell PT box-girder, A/H concrete pylons & 6-pile cofferdams",
    concreteSteel: "5,369 m³ concrete · 1,718 t rebar & stay cables",
    earthwork: "5,184 m³ cofferdam & abutment cut/fill",
  },
  {
    id: 0,
    name: "Road",
    spec: "ARCH 110m · EL +118.4m · 5-Layer Pavement & Arch X-Ray",
    boq: "11.40 Cr INR",
    datum: "0+000 to 0+320 · Arch Span 110m · Deck EL +118.4m",
    clearance: "31.4m gorge clearance · 2.4% highway corridor grade",
    structureSummary: "Twin parabolic RC box-arch ribs, precast I-girders & MSE walls",
    concreteSteel: "3,840 m³ concrete · 912 t rebar & PT tendons",
    earthwork: "8,620 m³ corridor benching & MSE fill",
  },
  {
    id: 2,
    name: "Pipeline",
    spec: "SPAN 165m · DN 1800 · Twin Main & Truss X-Ray",
    boq: "9.25 Cr INR",
    datum: "0+000 to 0+280 · Clear Span 165m · Portal EL +126.8m",
    clearance: "24.6m floodway clearance · 0.8% hydraulic gradient",
    structureSummary: "Twin DN-1800 steel mains, 3D Warren truss & A-frame portals",
    concreteSteel: "1,920 m³ thrust concrete · 1,340 t casing & truss steel",
    earthwork: "3,410 m³ anchor block & trench excavation",
  },
  {
    id: 3,
    name: "Dam",
    spec: "CREST 210m · HWL +184.0m · Monolith & Penstock X-Ray",
    boq: "46.50 Cr INR",
    datum: "Crest 210m · HWL +184.0m · Tailwater EL +118.0m",
    clearance: "66.0m hydraulic head · 4-bay radial Tainter ogee spillway",
    structureSummary: "Double-curvature arch-gravity monoliths, galleries & steel penstock",
    concreteSteel: "28,450 m³ mass concrete · 3,680 t rebar, gates & anchors",
    earthwork: "14,900 m³ keyway trench & stilling basin rock cut",
  },
  {
    id: 4,
    name: "Building",
    spec: "48m × 32m · EL +156.0m · 6F Shear-Core & PT Slab X-Ray",
    boq: "18.60 Cr INR",
    datum: "48m × 32m footprint · 6 Stories · Roof EL +156.0m",
    clearance: "Stepped hillside podium · 4.2m typical structural floor-to-floor",
    structureSummary: "Coupled RC shear-wall core, moment girders, PT slabs & caissons",
    concreteSteel: "6,480 m³ structural concrete · 1,490 t rebar & PT tendons",
    earthwork: "6,740 m³ hillside podium benching & caisson spoil",
  },
];

const SHOWCASE_VIEWS: {
  id: 0 | 1 | 2;
  label: string;
  mode: PlatformCameraMode;
  badge: string;
}[] = [
  {
    id: 0,
    label: "Site & Longitudinal Profiles",
    mode: "profile",
    badge: "Longitudinal Profile · Terrain & Clearance",
  },
  {
    id: 1,
    label: "5-Layer 3D Workspace",
    mode: "workspace",
    badge: "5-Layer BIM Workspace · Exploded Cutaway",
  },
  {
    id: 2,
    label: "Live Preliminary BOQ",
    mode: "boq",
    badge: "Survey Takeoff & Synced Prelim. BOQ",
  },
];

const FIVE_TIERS = [
  { id: "subsurface", name: "Subsurface & Foundations", detail: "Cofferdams, 6-pile caps, helical cages, starter dowels & cut/fill" },
  { id: "core", name: "Primary Structural Core", detail: "Pylons, arch ribs, pot bearings, moment girders & monoliths" },
  { id: "rebar", name: "Internal Rebar & PT Ducts", detail: "Hollow diaphragms, 3D rebar cages, galleries & draped PT tendons" },
  { id: "decks", name: "Decks & Slabs", detail: "Box-girders, I-girders, PT drop-panel slabs & wearing courses" },
  { id: "envelope", name: "Outer Envelope", detail: "Stay cables, trusses, Tainter gates, louvers & solar canopies" },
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
  const intelligenceRef = useRef<HTMLElement>(null);
  const platformRef = useRef<HTMLElement>(null);
  const lastScrollTierRef = useRef<number | null>(null);
  const pointer = useRef({ x: 0, y: 0 });
  const modalRef = useRef<HTMLDivElement>(null);
  const [scrolled, setScrolled] = useState(false);
  const [stagePast, setStagePast] = useState(false);
  const [inPlatform, setInPlatform] = useState(false);
  const [platformInteracted, setPlatformInteracted] = useState(false);
  const [layerSpread, setLayerSpread] = useState(0);
  const [compact, setCompact] = useState(false);
  const [pageHidden, setPageHidden] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [systemIndex, setSystemIndex] = useState(0);
  const [showcaseIndex, setShowcaseIndex] = useState<0 | 1 | 2>(0);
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

      const intelEl = intelligenceRef.current;
      const platEl = platformRef.current;
      const containerRectTop = container.getBoundingClientRect().top;
      const intelRect = intelEl?.getBoundingClientRect();
      const hasIntelLayout = Boolean(intelRect && intelRect.height > 0);
      const intelTop = hasIntelLayout ? intelRect!.top - containerRectTop + scrollTop : vh * 0.92;
      const intelHeight = hasIntelLayout ? intelRect!.height : vh * 1.9;
      const intelBottom = intelTop + intelHeight;

      const platRect = platEl?.getBoundingClientRect();
      const hasPlatLayout = Boolean(platRect && platRect.height > 0);
      const platTop = hasPlatLayout ? platRect!.top - containerRectTop + scrollTop : intelBottom;
      const platHeight = hasPlatLayout ? platRect!.height : vh * 0.95;
      const platBottom = platTop + platHeight;

      const intelScrollStart = Math.max(80, intelTop - vh * 0.18);
      const intelScrollEnd = Math.max(intelScrollStart + 120, intelBottom - vh * 0.88);

      // Auto-reset to default full-page assembled 3D hero view whenever rolling back to the first page (#top)
      if (scrollTop < Math.max(60, intelTop - vh * 0.48)) {
        lastScrollTierRef.current = null;
        setActiveTier((prev) => (prev !== null ? null : prev));
        setInPlatform((prev) => (prev ? false : prev));
        setPlatformInteracted((prev) => (prev ? false : prev));
      } else if (scrollTop >= intelScrollStart && scrollTop <= intelScrollEnd) {
        // Automatically cycle through all 5 BIM layers (01 -> 05) as the user scrolls through #intelligence
        const progress = Math.min(0.9999, Math.max(0, (scrollTop - intelScrollStart) / (intelScrollEnd - intelScrollStart)));
        const scrollTier = Math.floor(progress * 5);
        if (lastScrollTierRef.current !== scrollTier) {
          lastScrollTierRef.current = scrollTier;
          setActiveTier(scrollTier);
        }
        setInPlatform((prev) => (prev ? false : prev));
        setPlatformInteracted((prev) => (prev ? false : prev));
      } else {
        if (scrollTop > intelScrollEnd + vh * 0.14) {
          lastScrollTierRef.current = null;
          setActiveTier((prev) => (prev !== null ? null : prev));
        }
        const nowInPlatform = scrollTop >= platTop - vh * 0.44 && scrollTop <= platBottom - vh * 0.12;
        setInPlatform((prev) => (prev !== nowInPlatform ? nowInPlatform : prev));
        if (!nowInPlatform) {
          setPlatformInteracted((prev) => (prev ? false : prev));
        }
      }

      // Drive 5-layer vertical separation on the single background 3D model as user scrolls into #intelligence
      const spreadIn = smoothstep(Math.max(40, intelTop - vh * 0.68), Math.max(120, intelTop - vh * 0.08), scrollTop);
      const spreadOut = 1 - smoothstep(intelBottom - vh * 0.42, intelBottom + vh * 0.04, scrollTop);
      const rawSpread = spreadIn * spreadOut;
      const quantizedSpread = rawSpread < 0.01 ? 0 : rawSpread > 0.99 ? 1 : Number(rawSpread.toFixed(2));
      setLayerSpread((prev) => (Math.abs(prev - quantizedSpread) >= 0.01 ? quantizedSpread : prev));

      // Keep background 3D terrain 100% unblurred through #top, #intelligence, AND #platform;
      // engage frosted scroll-blur veil only when scrolling past #platform down into #faq
      setStagePast(scrollTop > platBottom - vh * 0.02);

      const fogIn = smoothstep(platBottom - vh * 0.46, platBottom - vh * 0.08, scrollTop);
      const fogSettle = 1 - smoothstep(platBottom - vh * 0.06, platBottom + vh * 0.35, scrollTop) * 0.68;
      const fogOpacity = fogIn * fogSettle * 0.86;
      const glass = smoothstep(platBottom - vh * 0.36, platBottom - vh * 0.02, scrollTop);

      container.style.setProperty("--fog-opacity", fogOpacity.toFixed(3));
      container.style.setProperty("--fog-shift", `${((1 - fogIn) * 6).toFixed(2)}%`);
      container.style.setProperty("--canvas-blur", `${(glass * 10).toFixed(1)}px`);
      container.style.setProperty("--terrain-blur", `${(glass * 36).toFixed(1)}px`);
      container.style.setProperty("--terrain-sat", `${(100 + glass * 40).toFixed(0)}%`);
      container.style.setProperty("--terrain-bright", `${(100 + glass * 4).toFixed(1)}%`);
      container.style.setProperty("--glass-top", (glass * 0.72).toFixed(3));
      container.style.setProperty("--glass-bot", (glass * 0.84).toFixed(3));
      container.style.setProperty("--glass-sheen", (glass * 0.52).toFixed(3));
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
  const activePlatformMode: PlatformCameraMode | null =
    activeTier === null && (inPlatform || platformInteracted) ? activeShowcase.mode : null;
  const effectiveSpread =
    activeTier !== null
      ? Math.max(layerSpread, 1)
      : activePlatformMode === "workspace"
      ? 1
      : activePlatformMode !== null
      ? 0
      : layerSpread;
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
    layerSpread: effectiveSpread,
    activeTier,
    platformMode: activePlatformMode,
    paused: compact || pageHidden || stagePast,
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
          <Link
            href="#top"
            aria-label="StruvoCivil home"
            onClick={() => {
              setActiveTier(null);
              setInPlatform(false);
              setPlatformInteracted(false);
            }}
          >
            <BrandWordmark size="nav" decorative />
          </Link>

          <nav className="geo-nav-links" aria-label="Homepage">
            <Link href="#intelligence">Intelligence</Link>
            <Link href="#platform">Platform</Link>
            <Link href="#faq">FAQ</Link>
            <Link href="/about">About</Link>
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
            <Link href="#intelligence" onClick={() => setMobileMenuOpen(false)}>Intelligence</Link>
            <Link href="#platform" onClick={() => setMobileMenuOpen(false)}>Platform</Link>
            <Link href="#faq" onClick={() => setMobileMenuOpen(false)}>FAQ</Link>
            <Link href="/about" onClick={() => setMobileMenuOpen(false)}>About</Link>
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
                Site pin to 3D BIM concept model &amp; synced preliminary BOQ — inspect bridges, roads, pipelines, dams,
                and structural frames with non-destructive 5-Layer X-Ray cutaways.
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
                      onClick={() => {
                        setSystemIndex(idx);
                      }}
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
          <section
            id="intelligence"
            ref={intelligenceRef}
            className="geo-spotlight-section geo-intelligence-scroll-section"
            aria-label="Think-First Site Intelligence and 5-Layer X-Ray"
          >
            <div className="geo-intelligence-sticky">
              <div className="geo-spotlight-left-blur" aria-hidden="true" />
              <div className="geo-spotlight-grid">
                <div className="geo-spotlight-copy">
                  <h2>Think-First Site Intelligence &amp; 5-Layer X-Ray</h2>
                  <p>
                    Scroll to step through all five structural BIM layers, or select any tier below to isolate
                    foundations, primary cores, internal 3D rebar &amp; post-tensioning ducts, decks, or outer envelopes
                    across all five assets.
                  </p>

                  <div className="geo-tier-list" role="list" aria-label="5-Tier Structural Inspection">
                    {FIVE_TIERS.map((tier, idx) => (
                      <button
                        key={tier.id}
                        type="button"
                        aria-pressed={activeTier === idx}
                        className={`geo-tier-item ${activeTier === idx ? "is-active" : ""}`}
                        onClick={() => setActiveTier((prev) => (prev === idx ? null : idx))}
                      >
                        <span className="geo-tier-index">0{idx + 1}</span>
                        <div>
                          <strong>{tier.name}</strong>
                          <span>{tier.detail}</span>
                        </div>
                      </button>
                    ))}
                  </div>
                </div>

                <div className="geo-spotlight-stage" aria-label="5-Layer live 3D BIM stage controls">
                  <div className="geo-hero-dock">
                    <div className="geo-bim-asset-pills" role="group" aria-label="Switch 5-layer 3D asset">
                      {SYSTEMS.map((sys, idx) => (
                        <button
                          key={sys.name}
                          type="button"
                          aria-pressed={idx === systemIndex}
                          className={idx === systemIndex ? "is-active" : ""}
                          onClick={() => {
                            setSystemIndex(idx);
                          }}
                        >
                          {sys.name}
                        </button>
                      ))}
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </section>

          <section
            id="platform"
            ref={platformRef}
            className="geo-spotlight-section geo-platform-stage-section"
            aria-label="From terrain context to preliminary BOQ"
          >
            <div className="geo-spotlight-left-blur" aria-hidden="true" />
            <div className="geo-spotlight-grid">
              <div className="geo-spotlight-copy">
                <h2>From terrain context to preliminary BOQ.</h2>
                <p>Everything needed to evaluate alignments, clearances, and quantities before detailed design.</p>

                <div
                  className="geo-platform-bullets"
                  role="tablist"
                  aria-label="Platform capabilities"
                  onKeyDown={(e) => {
                    if (e.key !== "ArrowDown" && e.key !== "ArrowUp" && e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
                    e.preventDefault();
                    const next = (
                      e.key === "ArrowDown" || e.key === "ArrowRight"
                        ? (showcaseIndex + 1) % 3
                        : (showcaseIndex + 2) % 3
                    ) as 0 | 1 | 2;
                    setShowcaseIndex(next);
                    setActiveTier(null);
                    setPlatformInteracted(true);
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
                      onClick={() => {
                        setShowcaseIndex(item.id);
                        setActiveTier(null);
                        setPlatformInteracted(true);
                      }}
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
                  className="geo-platform-ledger"
                >
                  {activeShowcase.id === 0 ? (
                    <>
                      <div className="geo-platform-ledger-row">
                        <span>Station &amp; vertical datum</span>
                        <strong>{activeSystem.datum}</strong>
                      </div>
                      <div className="geo-platform-ledger-row">
                        <span>Corridor grade &amp; clearance</span>
                        <strong>{activeSystem.clearance}</strong>
                      </div>
                      <div className="geo-platform-ledger-row">
                        <span>Terrain survey mesh</span>
                        <strong>Live TIN triangulation &amp; elevation contours</strong>
                      </div>
                    </>
                  ) : activeShowcase.id === 1 ? (
                    <>
                      <div className="geo-platform-ledger-row">
                        <span>Active 3D BIM workspace</span>
                        <strong>{activeSystem.structureSummary}</strong>
                      </div>
                      <div className="geo-platform-ledger-row">
                        <span>Non-destructive inspection</span>
                        <strong>5 exploded tiers · Section cutaway &amp; X-Ray</strong>
                      </div>
                      <div className="geo-platform-ledger-row">
                        <span>Downstream deliverables</span>
                        <strong>3D GLB · GeoJSON Alignment · PDF Report</strong>
                      </div>
                    </>
                  ) : (
                    <>
                      <div className="geo-platform-ledger-row">
                        <span>Structural concrete &amp; steel</span>
                        <strong>{activeSystem.concreteSteel}</strong>
                      </div>
                      <div className="geo-platform-ledger-row">
                        <span>Earthwork cut / fill</span>
                        <strong>{activeSystem.earthwork}</strong>
                      </div>
                      <div className="geo-platform-ledger-row">
                        <span>Synced preliminary BOQ</span>
                        <strong className="geo-platform-boq-value">{activeSystem.boq}</strong>
                      </div>
                    </>
                  )}
                </div>
              </div>

              <div className="geo-spotlight-stage" aria-label="Live 3D platform stage controls">
                <div className="geo-hero-dock">
                  <div className="geo-bim-asset-pills" role="group" aria-label="Switch platform 3D asset">
                    {SYSTEMS.map((sys, idx) => (
                      <button
                        key={sys.name}
                        type="button"
                        aria-pressed={idx === systemIndex}
                        className={idx === systemIndex ? "is-active" : ""}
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
              <BrandLogo variant="primary" className="w-48" decorative loading="lazy" />
            </Link>
            <p className="geo-footer-sub">
              Conceptual 3D infrastructure modeling, site relief analysis, and preliminary BOQ estimation on real terrain.
            </p>
          </div>

          <div className="geo-footer-col">
            <h3>Navigation</h3>
            <nav aria-label="Footer navigation">
              <Link href="#intelligence">Intelligence</Link>
              <Link href="#platform">Platform</Link>
              <Link href="#faq">FAQ</Link>
              <Link href="/about">About</Link>
            </nav>
          </div>

          <div className="geo-footer-col">
            <h3>Infrastructure</h3>
            <ul>
              <li>Cable-Stayed &amp; Box-Girder Bridges</li>
              <li>Highways &amp; Arch-Viaduct Corridors</li>
              <li>Transmission Pipelines &amp; Trusses</li>
              <li>Arch-Gravity Dams &amp; Spillways</li>
              <li>Hillside Podiums &amp; Structural Frames</li>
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
              poster="/media/boq-estimate.png"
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
