"use client";

import { useRef, useState, type KeyboardEvent } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowRight,
  Check,
  Compass,
  Film,
  Layers,
  ReceiptText,
  ScanEye,
} from "lucide-react";
import PublicSiteFooter from "@/components/landing/PublicSiteFooter";
import PublicHeroContours from "@/components/public/PublicHeroContours";
import PublicSiteHeader from "@/components/public/PublicSiteHeader";
import { appEntryPath } from "@/lib/auth-routes";

interface WalkthroughChapter {
  id: string;
  tabLabel: string;
  title: string;
  summary: string;
  bullets: readonly string[];
  imageSrc: string;
  imageAlt: string;
  crop: "viewport" | "full";
  helpHref: string;
  preliminaryBadge?: string;
  icon: typeof Compass;
}

const CHAPTERS: readonly WalkthroughChapter[] = [
  {
    id: "site-terrain",
    tabLabel: "Site & real terrain",
    title: "Site & real terrain",
    summary:
      "Start on real topographic relief and satellite context, or attach your own survey file with its coordinate reference system and vertical datum.",
    bullets: [
      "Frame your parcel boundary directly over real site contours and elevation.",
      "Keep coordinates and vertical datum aligned from concept through export.",
      "Capture site context before placing structural corridors or building footprints.",
    ],
    imageSrc: "/media/walkthrough-poster.png",
    imageAlt:
      "StruvoCivil 3D terrain viewport showing a flyover alignment framed inside a surveyed site boundary",
    crop: "viewport",
    helpHref: "/help-center?article=terrain-and-survey-data",
    icon: Compass,
  },
  {
    id: "workspace-3d",
    tabLabel: "3D model workspace",
    title: "3D model workspace",
    summary:
      "Orbit, measure, and refine parametric 3D structures across Architecture, Structural, MEPF, and Civil & Infra inside one connected environment.",
    bullets: [
      "Inspect decks, piers, shear cores, and site clearances in real-time 3D.",
      "Adjust spans, alignments, and structural parameters with immediate visual feedback.",
      "Switch smoothly between select, orbit, measurement, and layer controls.",
    ],
    imageSrc: "/media/workspace-3d.png",
    imageAlt:
      "StruvoCivil 3D model workspace spotlighting an elevated bridge deck and pier layout over the site grid",
    crop: "viewport",
    helpHref: "/help-center?article=all-four-disciplines",
    icon: Layers,
  },
  {
    id: "section-xray",
    tabLabel: "Section & X-Ray inspection",
    title: "Section & X-Ray inspection",
    summary:
      "Look inside concrete shells, rebar cages, and post-tensioned tendons with non-destructive X-Ray transparency and horizontal or longitudinal cutaway planes.",
    bullets: [
      "Toggle Solid, X-Ray Concrete, or Ghost Envelope views without editing geometry.",
      "Slice horizontally (Z-slice) or longitudinally (X-slice) to verify clearances.",
      "Display-only inspection leaves saved models, revisions, and BOQ figures untouched.",
    ],
    imageSrc: "/media/xray-cutaway.png",
    imageAlt:
      "StruvoCivil Section and X-Ray panel with X-Ray Concrete mode and cutaway slice sliders open over the 3D viewport",
    crop: "viewport",
    helpHref: "/help-center?article=layers-section-and-xray",
    icon: ScanEye,
  },
  {
    id: "preliminary-boq",
    tabLabel: "Live preliminary BOQ",
    title: "Live preliminary BOQ",
    summary:
      "Review concrete, cement, reinforcing steel, and excavation quantities grouped by project phase, synced directly to the active design scenario.",
    bullets: [
      "Break down quantities across Foundation, Structure, Road, Pipeline, and Finishing.",
      "Compare recorded design scenarios and export saved schedules as CSV.",
      "Review early planning estimates clearly tagged for licensed engineering sign-off.",
    ],
    imageSrc: "/media/boq-estimate.png",
    imageAlt:
      "StruvoCivil Material Estimation and BOQ screen showing preliminary planning quantities, phase tabs, and verification notice",
    crop: "full",
    helpHref: "/help-center?article=boq-units-and-currencies",
    preliminaryBadge: "Preliminary planning example",
    icon: ReceiptText,
  },
] as const;

interface ShowcaseCard {
  id: string;
  system: string;
  title: string;
  summary: string;
  imageSrc: string;
  imageAlt: string;
  href: string;
}

const SHOWCASE_CARDS: readonly ShowcaseCard[] = [
  {
    id: "bridge",
    system: "Civil & Infra",
    title: "Bridges",
    summary:
      "Cable-stayed and box-girder river crossings fitted to valley contours and pier elevations.",
    imageSrc: "/media/cards/bridge-map-3d.jpg",
    imageAlt: "3D cable-stayed bridge spanning a river valley with topographic terrain contours",
    href: "/?system=bridge#top",
  },
  {
    id: "building",
    system: "Architecture · Structural · MEPF",
    title: "Buildings",
    summary:
      "Multi-storey structural frames, core walls, rooftop plant zones, and terraced podium grading.",
    imageSrc: "/media/cards/building-map-3d.jpg",
    imageAlt: "3D multi-storey commercial building with structural frame and surrounding urban contour blocks",
    href: "/?system=building#top",
  },
  {
    id: "road",
    system: "Corridors & Interchanges",
    title: "Roads",
    summary:
      "Multi-lane highway alignments, curved flyover ramps, underpass box culverts, and cut/fill slopes.",
    imageSrc: "/media/cards/road-map-3d.jpg",
    imageAlt: "3D highway corridor with curved interchange ramp, culvert crossing, and graded embankments",
    href: "/?system=road#top",
  },
] as const;

export default function WalkthroughPageView() {
  const [activeIndex, setActiveIndex] = useState(0);
  const tabRefs = useRef<(HTMLButtonElement | null)[]>([]);
  const activeChapter = CHAPTERS[activeIndex] ?? CHAPTERS[0];
  const dashboardHref = appEntryPath("/dashboard");

  const handleTabKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    let nextIndex: number | null = null;
    if (event.key === "ArrowRight") {
      nextIndex = (activeIndex + 1) % CHAPTERS.length;
    } else if (event.key === "ArrowLeft") {
      nextIndex = (activeIndex - 1 + CHAPTERS.length) % CHAPTERS.length;
    } else if (event.key === "Home") {
      nextIndex = 0;
    } else if (event.key === "End") {
      nextIndex = CHAPTERS.length - 1;
    }

    if (nextIndex === null) return;
    event.preventDefault();
    setActiveIndex(nextIndex);
    tabRefs.current[nextIndex]?.focus();
  };

  return (
    <div className="sc-pub-page wt-page">
      <PublicSiteHeader active="walkthrough" sectionLabel="Walkthrough" />

      <main className="wt-main">
        <section className="wt-hero" aria-labelledby="wt-hero-heading">
          <PublicHeroContours viewBox="0 0 1440 360" opacity={0.5} />

          <div className="wt-hero-inner">
            <span className="sc-pub-badge">
              <Film size={14} strokeWidth={1.85} aria-hidden="true" />
              <span>Product walkthrough</span>
            </span>

            <h1 id="wt-hero-heading">See StruvoCivil from site to export.</h1>

            <p className="wt-hero-lead">
              Follow one connected workflow from real-terrain setup and 3D structural modeling to
              non-destructive Section &amp; X-Ray inspection and synchronized preliminary BOQs.
            </p>

            <div className="wt-hero-actions">
              <Link href={dashboardHref} className="sc-btn-primary">
                <span>Launch StruvoCivil</span>
                <ArrowRight size={15} strokeWidth={1.85} aria-hidden="true" />
              </Link>
              <Link href="/help-center" className="sc-btn-secondary">
                Read Help Center
              </Link>
            </div>
          </div>
        </section>

        <section className="wt-video-section" aria-labelledby="wt-video-heading">
          <div className="wt-section-head">
            <p className="sc-pub-kicker">Full product reel</p>
            <h2 id="wt-video-heading">Watch the end-to-end workspace tour</h2>
          </div>

          <div className="wt-video-frame">
            <video
              className="wt-video-player"
              src="/media/struvocivil-walkthrough.webm"
              poster="/media/walkthrough-poster.png"
              controls
              playsInline
              preload="metadata"
              aria-label="StruvoCivil product walkthrough video"
            />
            <div className="wt-video-caption">
              <span>3D Terrain · Think-First Brief · Section &amp; X-Ray · Synchronized BOQ</span>
              <span className="wt-video-meta">HD capture · Play anytime</span>
            </div>
          </div>
        </section>

        <section className="wt-chapters-section" aria-labelledby="wt-chapters-heading">
          <div className="wt-section-head">
            <p className="sc-pub-kicker">Interactive 4-step tour</p>
            <h2 id="wt-chapters-heading">Inspect each stage inside the workspace</h2>
            <p className="wt-section-sub">
              Select a chapter below or use arrow keys to move through site framing, 3D modeling,
              X-Ray cutaways, and preliminary quantity estimation.
            </p>
          </div>

          <div
            className="wt-tablist"
            role="tablist"
            aria-label="Walkthrough chapters"
            onKeyDown={handleTabKeyDown}
          >
            {CHAPTERS.map((chapter, index) => {
              const isSelected = index === activeIndex;
              const tabId = `wt-tab-${chapter.id}`;
              const panelId = `wt-panel-${chapter.id}`;
              return (
                <button
                  key={chapter.id}
                  ref={(el) => {
                    tabRefs.current[index] = el;
                  }}
                  type="button"
                  role="tab"
                  id={tabId}
                  aria-selected={isSelected}
                  aria-controls={panelId}
                  tabIndex={isSelected ? 0 : -1}
                  className="wt-tab"
                  onClick={() => setActiveIndex(index)}
                >
                  {chapter.tabLabel}
                </button>
              );
            })}
          </div>

          <div className="wt-chapter-stage">
            <div
              role="tabpanel"
              id={`wt-panel-${activeChapter.id}`}
              aria-labelledby={`wt-tab-${activeChapter.id}`}
              className="wt-chapter-panel"
            >
              <div className="wt-chapter-media" data-crop={activeChapter.crop}>
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={activeChapter.imageSrc} alt={activeChapter.imageAlt} />
              </div>

              <div className="wt-chapter-copy">
                <div className="wt-chapter-meta">
                  <span className="wt-chapter-num" aria-hidden="true">
                    <activeChapter.icon size={15} strokeWidth={1.85} />
                  </span>
                  {activeChapter.preliminaryBadge && (
                    <span className="wt-chapter-pill">{activeChapter.preliminaryBadge}</span>
                  )}
                </div>

                <h3>{activeChapter.title}</h3>
                <p className="wt-chapter-summary">{activeChapter.summary}</p>

                <ul className="wt-chapter-bullets">
                  {activeChapter.bullets.map((bullet) => (
                    <li key={bullet}>
                      <Check size={15} strokeWidth={1.85} className="wt-bullet-icon" aria-hidden="true" />
                      <span>{bullet}</span>
                    </li>
                  ))}
                </ul>

                <div className="wt-chapter-footer">
                  <Link href={activeChapter.helpHref} className="wt-chapter-help-link">
                    Read guide in Help Center →
                  </Link>
                </div>
              </div>
            </div>
          </div>

          <div className="wt-notice" role="note" aria-label="Preliminary planning and engineering review notice">
            <AlertTriangle size={18} strokeWidth={1.85} className="wt-notice-icon" aria-hidden="true" />
            <div>
              <strong>Preliminary BOQ &amp; licensed review notice:</strong>{" "}
              Quantity takeoffs and cost figures shown in the BOQ preview are a preliminary planning
              example only. Unverified site conditions (including soil bearing capacity, groundwater,
              buried utilities, and local bylaws) must be confirmed on site, and all engineering outputs
              require licensed professional verification before construction.
            </div>
          </div>
        </section>

        <section className="wt-gallery-section" aria-labelledby="wt-gallery-heading">
          <div className="wt-section-head">
            <p className="sc-pub-kicker">3D terrain showcase</p>
            <h2 id="wt-gallery-heading">Explore structural systems in 3D</h2>
            <p className="wt-section-sub">
              Jump directly to an interactive 3D terrain concept on the StruvoCivil homepage.
            </p>
          </div>

          <div className="wt-gallery-grid">
            {SHOWCASE_CARDS.map((card) => (
              <Link key={card.id} href={card.href} className="wt-gallery-card">
                <div className="wt-gallery-media">
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img src={card.imageSrc} alt={card.imageAlt} />
                </div>
                <div className="wt-gallery-body">
                  <span className="wt-gallery-kicker">{card.system}</span>
                  <h3>{card.title}</h3>
                  <p>{card.summary}</p>
                  <span className="wt-gallery-cta">
                    <span>Open 3D preview</span>
                    <ArrowRight size={14} strokeWidth={1.85} aria-hidden="true" />
                  </span>
                </div>
              </Link>
            ))}
          </div>
        </section>

        <section className="wt-callout-band" aria-label="Get started with StruvoCivil">
          <div className="sc-pub-callout">
            <div>
              <h2>Ready to test your own site or brief?</h2>
              <p>
                Open the workspace to model terrain, structures, and preliminary schedules, or browse
                detailed guides in the Help Center.
              </p>
            </div>
            <div className="sc-pub-callout-actions">
              <Link href={dashboardHref} className="sc-btn-primary">
                <span>Launch StruvoCivil</span>
                <ArrowRight size={15} strokeWidth={1.85} aria-hidden="true" />
              </Link>
              <Link href="/help-center" className="sc-btn-secondary">
                Explore Help Center
              </Link>
            </div>
          </div>
        </section>
      </main>

      <PublicSiteFooter width="site" />
    </div>
  );
}
