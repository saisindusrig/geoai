"use client";

import { useEffect, useRef, useState } from "react";
import { Layers, MapPin, Sparkles } from "lucide-react";
import "./how-it-works.css";

type StepSpec = {
  station: string;
  title: string;
  body: string;
  detail: string;
  tags: readonly string[];
  progress: number;
  cursorLeft: string;
  icon: typeof MapPin;
};

const STEPS: readonly StepSpec[] = [
  {
    station: "STA 0+00",
    title: "Pick your site",
    body: "Search a location or import survey data with its CRS and vertical datum. Terrain, contours, slope and aspect load automatically.",
    detail: "Set your parcel boundary on real terrain or upload survey coordinates. Elevation contours and site relief are ready in seconds.",
    tags: ["Contours & slope", "Survey import", "CRS & datum"],
    progress: 14.5,
    cursorLeft: "10%",
    icon: MapPin,
  },
  {
    station: "STA 0+50",
    title: "Generate a concept",
    body: "Choose a bridge, road, pipeline, dam or building, or brief the StruvoCivil Assistant with text, a drawing or a photo.",
    detail: "Turn plain-English goals, sketches, or reference drawings into parametric 3D structural layouts across all five layers.",
    tags: ["5 structural systems", "Sketch & photo brief", "Editable spans"],
    progress: 50,
    cursorLeft: "50%",
    icon: Sparkles,
  },
  {
    station: "STA 1+00",
    title: "Inspect, estimate & export",
    body: "Review all five structural layers with Section & X-Ray, watch the preliminary BOQ update live, then export your deliverables.",
    detail: "Cut non-destructive X-Ray sections, verify synchronized concrete and steel quantities, and export ready-to-share packages.",
    tags: ["Section & X-Ray", "Live BOQ", "GLB · PDF · CSV · IFC4"],
    progress: 100,
    cursorLeft: "90%",
    icon: Layers,
  },
];

const CONTOUR_CURVE =
  "M 20 186 C 95 194, 128 234, 192 234 C 325 234, 430 102, 600 102 C 770 102, 875 234, 1008 234 C 1072 234, 1105 194, 1180 186";
const CONTOUR_ECHO_A =
  "M 20 202 C 105 212, 134 252, 198 252 C 335 252, 438 122, 600 122 C 762 122, 868 252, 1002 252 C 1066 252, 1098 212, 1180 202";
const CONTOUR_ECHO_B =
  "M 20 218 C 115 228, 140 270, 206 270 C 345 270, 444 142, 600 142 C 756 142, 860 270, 994 270 C 1058 270, 1092 228, 1180 218";

function SiteDiagram() {
  return (
    <svg key="site" viewBox="0 0 520 210" className="geo-hiw-diagram" aria-hidden="true">
      {/* Topographic contour rings */}
      <ellipse
        cx="245"
        cy="108"
        rx="190"
        ry="74"
        fill="none"
        stroke="#cbd5e1"
        strokeWidth="1.2"
        pathLength="100"
        className="geo-hiw-draw"
      />
      <ellipse
        cx="248"
        cy="106"
        rx="145"
        ry="56"
        fill="none"
        stroke="#94a3b8"
        strokeOpacity="0.65"
        strokeWidth="1.2"
        pathLength="100"
        className="geo-hiw-draw"
      />
      <ellipse
        cx="252"
        cy="104"
        rx="102"
        ry="39"
        fill="#f0fdfa"
        stroke="#0f766e"
        strokeOpacity="0.45"
        strokeWidth="1.2"
        pathLength="100"
        className="geo-hiw-draw-delay"
      />
      <ellipse
        cx="255"
        cy="102"
        rx="58"
        ry="22"
        fill="#ccfbf1"
        fillOpacity="0.45"
        stroke="#0f766e"
        strokeWidth="1.4"
        pathLength="100"
        className="geo-hiw-draw-delay"
      />
      {/* Survey parcel boundary */}
      <polygon
        points="162,74 338,62 356,138 190,152 146,118"
        fill="rgba(15,118,110,0.06)"
        stroke="#0f766e"
        strokeWidth="2"
        strokeDasharray="6 4"
        className="geo-hiw-fade-in"
      />
      {/* Survey vertices & center datum pin */}
      {[
        [162, 74],
        [338, 62],
        [356, 138],
        [190, 152],
        [146, 118],
      ].map(([x, y]) => (
        <circle key={`${x}-${y}`} cx={x} cy={y} r="3.5" fill="#ffffff" stroke="#0f766e" strokeWidth="1.8" className="geo-hiw-fade-in" />
      ))}
      <g className="geo-hiw-fade-in-2">
        <line x1="255" y1="88" x2="255" y2="116" stroke="#0f766e" strokeWidth="1.2" strokeOpacity="0.7" />
        <line x1="241" y1="102" x2="269" y2="102" stroke="#0f766e" strokeWidth="1.2" strokeOpacity="0.7" />
        <circle cx="255" cy="102" r="5" fill="#0f766e" />
        <rect x="278" y="88" width="96" height="24" rx="6" fill="#0f172a" />
        <text x="326" y="104" textAnchor="middle" fill="#ffffff" fontSize="10" fontFamily="ui-monospace, monospace" fontWeight="600">
          EL +142.8 m
        </text>
      </g>
      <g className="geo-hiw-fade-in-2">
        <rect x="34" y="156" width="136" height="24" rx="6" fill="#ffffff" stroke="#e2e8f0" />
        <text x="102" y="172" textAnchor="middle" fill="#475569" fontSize="10" fontFamily="ui-monospace, monospace" fontWeight="600">
          CRS: WGS84 / UTM
        </text>
      </g>
    </svg>
  );
}

function ConceptDiagram() {
  return (
    <svg key="concept" viewBox="0 0 520 210" className="geo-hiw-diagram" aria-hidden="true">
      {/* Ground relief datum */}
      <path
        d="M 24 162 Q 112 132 195 162 T 372 162 T 496 154"
        fill="none"
        stroke="#94a3b8"
        strokeWidth="1.4"
        strokeDasharray="4 4"
        className="geo-hiw-fade-in"
      />
      {/* Bridge deck */}
      <line
        x1="44"
        y1="118"
        x2="476"
        y2="118"
        stroke="#0f172a"
        strokeWidth="4.5"
        strokeLinecap="round"
        pathLength="100"
        className="geo-hiw-draw"
      />
      <line
        x1="44"
        y1="124"
        x2="476"
        y2="124"
        stroke="#0f766e"
        strokeWidth="2"
        pathLength="100"
        className="geo-hiw-draw-delay"
      />
      {/* Twin A-frame pylons + pile caps */}
      {[166, 354].map((px) => (
        <g key={px}>
          <path
            d={`M ${px - 10} 166 L ${px} 44 L ${px + 10} 166`}
            fill="none"
            stroke="#0f172a"
            strokeWidth="3.5"
            strokeLinejoin="round"
            pathLength="100"
            className="geo-hiw-draw"
          />
          <rect x={px - 22} y="164" width="44" height="10" rx="2" fill="#e2e8f0" stroke="#475569" strokeWidth="1.2" className="geo-hiw-fade-in" />
          {[px - 14, px, px + 14].map((pileX) => (
            <line key={pileX} x1={pileX} y1="174" x2={pileX} y2="192" stroke="#64748b" strokeWidth="2.4" className="geo-hiw-fade-in" />
          ))}
        </g>
      ))}
      {/* Cable stays fanning from pylons to deck */}
      {[
        [166, 54, 72],
        [166, 66, 102],
        [166, 78, 132],
        [166, 54, 250],
        [166, 66, 224],
        [166, 78, 198],
        [354, 54, 270],
        [354, 66, 296],
        [354, 78, 322],
        [354, 54, 448],
        [354, 66, 418],
        [354, 78, 388],
      ].map(([x1, y1, x2], i) => (
        <line
          key={i}
          x1={x1}
          y1={y1}
          x2={x2}
          y2="117"
          stroke="#0f766e"
          strokeOpacity="0.7"
          strokeWidth="1.25"
          pathLength="100"
          className="geo-hiw-draw-delay"
        />
      ))}
      {/* Dimension callout + prompt chip */}
      <g className="geo-hiw-fade-in-2">
        <line x1="166" y1="26" x2="354" y2="26" stroke="#64748b" strokeWidth="1" />
        <line x1="166" y1="21" x2="166" y2="31" stroke="#64748b" strokeWidth="1" />
        <line x1="354" y1="21" x2="354" y2="31" stroke="#64748b" strokeWidth="1" />
        <rect x="210" y="16" width="100" height="20" rx="5" fill="#f8fafc" />
        <text x="260" y="29" textAnchor="middle" fill="#0f766e" fontSize="10" fontFamily="ui-monospace, monospace" fontWeight="600">
          SPAN · 180 m
        </text>
      </g>
    </svg>
  );
}

function DeliverablesDiagram() {
  const layers = [
    { label: "Envelope & stays", y: 30, fill: "#0f766e", opacity: 0.9 },
    { label: "Decks & slabs", y: 62, fill: "#0f766e", opacity: 0.65 },
    { label: "Structural core", y: 94, fill: "#334155", opacity: 0.85 },
    { label: "Rebar & PT ducts", y: 126, fill: "#64748b", opacity: 0.72 },
    { label: "Foundations", y: 158, fill: "#94a3b8", opacity: 0.85 },
  ];

  return (
    <svg key="export" viewBox="0 0 520 210" className="geo-hiw-diagram" aria-hidden="true">
      {/* Stacked 5-layer cutaway bars */}
      {layers.map((layer, index) => (
        <g
          key={layer.label}
          className="geo-hiw-slide-layer"
          style={{ animationDelay: `${index * 65}ms` }}
        >
          <polygon
            points={`36,${layer.y + 8} 198,${layer.y + 8} 218,${layer.y - 6} 56,${layer.y - 6}`}
            fill={layer.fill}
            fillOpacity={layer.opacity}
          />
          <text
            x="48"
            y={layer.y + 5}
            fill="#ffffff"
            fontSize="9.5"
            fontWeight="600"
            fontFamily="ui-sans-serif, system-ui, sans-serif"
          >
            {layer.label}
          </text>
        </g>
      ))}

      {/* X-Ray cutaway vertical datum */}
      <line
        x1="242"
        y1="20"
        x2="242"
        y2="184"
        stroke="#0f766e"
        strokeWidth="1.4"
        strokeDasharray="4 4"
        className="geo-hiw-fade-in"
      />

      {/* Synchronized BOQ mini-card */}
      <g className="geo-hiw-fade-in-2">
        <rect x="266" y="28" width="224" height="106" rx="12" fill="#ffffff" stroke="#e2e8f0" strokeWidth="1.2" />
        <text x="284" y="50" fill="#0f766e" fontSize="10" fontFamily="ui-monospace, monospace" fontWeight="700">
          LIVE BOQ · SYNCED
        </text>
        {[
          ["Concrete", "1,420 m³", 72],
          ["Rebar", "168 t", 94],
          ["Struct. steel", "94 t", 116],
        ].map(([name, qty, y]) => (
          <g key={String(name)}>
            <text x="284" y={Number(y)} fill="#475569" fontSize="11.5" fontWeight="500">
              {name}
            </text>
            <text x="472" y={Number(y)} textAnchor="end" fill="#0f172a" fontSize="11.5" fontFamily="ui-monospace, monospace" fontWeight="600">
              {qty}
            </text>
          </g>
        ))}
      </g>

      {/* Export format pills */}
      <g className="geo-hiw-fade-in-2">
        {["GLB", "PDF", "CSV", "IFC4"].map((fmt, i) => (
          <g key={fmt} transform={`translate(${266 + i * 58} 150)`}>
            <rect width="50" height="24" rx="6" fill={i === 0 ? "#0f766e" : "#ffffff"} stroke={i === 0 ? "#0f766e" : "#cbd5e1"} />
            <text
              x="25"
              y="16"
              textAnchor="middle"
              fill={i === 0 ? "#ffffff" : "#0f172a"}
              fontSize="10"
              fontFamily="ui-monospace, monospace"
              fontWeight="700"
            >
              {fmt}
            </text>
          </g>
        ))}
      </g>
    </svg>
  );
}

const DIAGRAMS = [SiteDiagram, ConceptDiagram, DeliverablesDiagram] as const;

export default function HowItWorksFlow({
  reduced = false,
  scrollDriven = false,
  activeStep,
  onStepSelect,
}: {
  reduced?: boolean;
  scrollDriven?: boolean;
  activeStep?: number;
  onStepSelect?: (index: number) => void;
}) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [internalActive, setInternalActive] = useState(0);
  const [inView, setInView] = useState(true);
  const [paused, setPaused] = useState(false);

  const active = activeStep ?? internalActive;

  useEffect(() => {
    const node = containerRef.current;
    if (!node || typeof IntersectionObserver === "undefined") return;
    setInView(false);
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          setInView(true);
        }
      },
      { threshold: 0.25 },
    );
    observer.observe(node);
    return () => observer.disconnect();
  }, []);

  const autoplay = !scrollDriven && inView && !paused && !reduced;

  useEffect(() => {
    if (!autoplay) return;
    const timer = window.setTimeout(() => {
      const next = (active + 1) % STEPS.length;
      if (activeStep === undefined) setInternalActive(next);
      onStepSelect?.(next);
    }, 5600);
    return () => window.clearTimeout(timer);
  }, [active, autoplay, activeStep, onStepSelect]);

  const selectStep = (index: number) => {
    if (activeStep === undefined) setInternalActive(index);
    onStepSelect?.(index);
    setPaused(true);
  };

  const handleKeyDown = (event: React.KeyboardEvent) => {
    const next =
      event.key === "ArrowRight" || event.key === "ArrowDown"
        ? (active + 1) % STEPS.length
        : event.key === "ArrowLeft" || event.key === "ArrowUp"
          ? (active + STEPS.length - 1) % STEPS.length
          : event.key === "Home"
            ? 0
            : event.key === "End"
              ? STEPS.length - 1
              : null;
    if (next === null) return;
    event.preventDefault();
    selectStep(next);
    containerRef.current?.querySelector<HTMLButtonElement>(`[data-hiw-node="${next}"]`)?.focus();
  };

  const current = STEPS[active];
  const ActiveDiagram = DIAGRAMS[active];
  const dashOffset = inView ? 100 - current.progress : 100;

  return (
    <div
      ref={containerRef}
      className="geo-hiw"
      onMouseEnter={() => setPaused(true)}
      onMouseLeave={() => setPaused(false)}
    >
      <header className="geo-hiw-header">
        <h2 id="how-heading">From site to estimate in three steps</h2>
        <p>No CAD setup. Start from the terrain you will actually build on.</p>
      </header>

      <div className="geo-hiw-map">
        <svg viewBox="0 0 1200 348" preserveAspectRatio="none" className="geo-hiw-curve-svg" aria-hidden="true">
          <path d={CONTOUR_ECHO_A} vectorEffect="non-scaling-stroke" className="geo-hiw-echo" />
          <path d={CONTOUR_ECHO_B} vectorEffect="non-scaling-stroke" className="geo-hiw-echo" />
          <path d={CONTOUR_CURVE} vectorEffect="non-scaling-stroke" className="geo-hiw-track" />
          <path
            d={CONTOUR_CURVE}
            pathLength="100"
            strokeDasharray="100"
            strokeDashoffset={dashOffset}
            vectorEffect="non-scaling-stroke"
            className="geo-hiw-progress"
          />
          <circle
            cx="1180"
            cy="186"
            r="4.5"
            className="geo-hiw-end-dot"
            style={{ opacity: inView && active === 2 ? 1 : 0.25 }}
          />
        </svg>

        <ol className="geo-hiw-list" aria-label="Three-step workflow" onKeyDown={handleKeyDown}>
          {STEPS.map((step, index) => {
            const Icon = step.icon;
            const isActive = index === active;
            const isPassed = index <= active;
            return (
              <li
                key={step.title}
                className="geo-hiw-station"
                data-index={index}
                data-active={isActive}
                data-passed={isPassed}
              >
                <button
                  type="button"
                  data-hiw-node={index}
                  aria-label={`Step ${index + 1}: ${step.title}`}
                  aria-pressed={isActive}
                  aria-controls="geo-hiw-preview"
                  className="geo-hiw-node"
                  onClick={() => selectStep(index)}
                  onFocus={() => setPaused(true)}
                >
                  <span className="geo-hiw-node-pulse" aria-hidden="true" />
                  <Icon size={22} strokeWidth={1.9} aria-hidden="true" />
                </button>

                <span className="geo-hiw-sta-tag" aria-hidden="true">
                  {step.station}
                </span>

                <div className="geo-hiw-copy" onClick={() => selectStep(index)}>
                  <div className="geo-hiw-copy-btn">
                    <span className="geo-hiw-copy-num" aria-hidden="true">
                      {index + 1}
                    </span>
                    <h3>{step.title}</h3>
                    <p>{step.body}</p>
                  </div>
                </div>
              </li>
            );
          })}
        </ol>
      </div>

      <div id="geo-hiw-preview" className="geo-hiw-stage" aria-live="polite">
        <div className="geo-hiw-stage-copy">
          <div>
            <h3>{current.title}</h3>
            <p>{current.detail}</p>
            <div className="geo-hiw-chips">
              {current.tags.map((tag) => (
                <span key={tag} className="geo-hiw-chip">
                  {tag}
                </span>
              ))}
            </div>
          </div>

          <div className="geo-hiw-stage-controls">
            <div className="geo-hiw-dots" role="tablist" aria-label="Preview step">
              {STEPS.map((step, index) => (
                <button
                  key={step.station}
                  type="button"
                  role="tab"
                  aria-selected={index === active}
                  aria-label={`Show ${step.title}`}
                  data-autoplay={autoplay}
                  className="geo-hiw-dot"
                  onClick={() => selectStep(index)}
                >
                  <span className="geo-hiw-dot-fill" />
                </button>
              ))}
            </div>
          </div>
        </div>

        <div className="geo-hiw-visual-wrap">
          <div className="geo-hiw-visual">
            <ActiveDiagram />
          </div>
          <div className="geo-hiw-ruler" aria-hidden="true">
            <span className="geo-hiw-ruler-cursor" style={{ left: current.cursorLeft }} />
            {STEPS.map((step, index) => (
              <span
                key={step.station}
                className="geo-hiw-ruler-label"
                data-active={index === active}
              >
                {step.station}
              </span>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
