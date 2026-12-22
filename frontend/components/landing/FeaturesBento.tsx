"use client";

import { useState } from "react";
import { Calculator, FileDown, Layers, ScanEye } from "lucide-react";
import "./features-bento.css";

const MODEL_LAYERS = [
  { id: "L5", name: "Envelope & stays", color: "#0f766e" },
  { id: "L4", name: "Decks & slabs", color: "#14b8a6" },
  { id: "L3", name: "Primary core", color: "#334155" },
  { id: "L2", name: "Rebar & PT ducts", color: "#64748b" },
  { id: "L1", name: "Foundations & piles", color: "#94a3b8" },
] as const;

const REVISIONS = [
  { id: "v12", note: "Initial terrain fit" },
  { id: "v13", note: "+18 m clear span" },
  { id: "v14", note: "PT tendon update", active: true },
] as const;

const EXPORTS = ["GLB", "PDF", "CSV", "GeoJSON", "STEP", "IFC4"] as const;

export default function FeaturesBento() {
  const [cutPct, setCutPct] = useState(52);
  const [spanMeters, setSpanMeters] = useState(120);

  const cutX = 28 + (cutPct / 100) * 464;
  const scale = spanMeters / 120;
  const boqRows = [
    { label: "Concrete (M40/M30)", value: `${Math.round(1420 * scale).toLocaleString("en-US")} m³`, pct: Math.round((spanMeters / 180) * 92) },
    { label: "Reinforcing steel", value: `${Math.round(168 * scale).toLocaleString("en-US")} t`, pct: Math.round((spanMeters / 180) * 78) },
    { label: "Structural steel", value: `${Math.round(94 * scale).toLocaleString("en-US")} t`, pct: Math.round((spanMeters / 180) * 64) },
  ];

  return (
    <div className="geo-fb">
      <header className="geo-fb-header">
        <h2 id="features-heading">Everything you need for early-stage design</h2>
        <p>Terrain, structure, quantities and deliverables in one workspace.</p>
      </header>

      <div className="geo-fb-grid">
        {/* Row 1: Two Interactive Hero Tools (7 col + 5 col) */}
        <article className="geo-fb-cell geo-fb-span-7">
          <div className="geo-fb-cell-top">
            <div>
              <div className="geo-fb-heading-row">
                <span className="geo-fb-icon" aria-hidden="true"><ScanEye size={17} /></span>
                <h3>Section &amp; X-Ray inspection</h3>
              </div>
              <p>Non-destructive cutaways and concrete transparency that never change saved geometry or quantities.</p>
            </div>
          </div>

          <div className="geo-fb-body">
            <svg viewBox="0 0 520 158" className="geo-fb-xray-svg" aria-hidden="true">
              <defs>
                <clipPath id="geo-fb-solid-clip">
                  <rect x="0" y="0" width={cutX} height="158" />
                </clipPath>
                <clipPath id="geo-fb-xray-clip">
                  <rect x={cutX} y="0" width={520 - cutX} height="158" />
                </clipPath>
              </defs>

              <g clipPath="url(#geo-fb-xray-clip)">
                <rect x="28" y="34" width="464" height="32" rx="3" fill="rgba(15,118,110,0.06)" stroke="#0f766e" strokeOpacity="0.45" strokeWidth="1.2" strokeDasharray="4 3" />
                <rect x="128" y="66" width="38" height="62" fill="rgba(15,118,110,0.05)" stroke="#0f766e" strokeOpacity="0.45" strokeWidth="1.2" strokeDasharray="4 3" />
                <rect x="354" y="66" width="38" height="62" fill="rgba(15,118,110,0.05)" stroke="#0f766e" strokeOpacity="0.45" strokeWidth="1.2" strokeDasharray="4 3" />
                <rect x="108" y="128" width="78" height="16" rx="2" fill="rgba(15,118,110,0.06)" stroke="#0f766e" strokeOpacity="0.45" strokeWidth="1.1" />
                <rect x="334" y="128" width="78" height="16" rx="2" fill="rgba(15,118,110,0.06)" stroke="#0f766e" strokeOpacity="0.45" strokeWidth="1.1" />
                <line x1="36" y1="40" x2="484" y2="40" stroke="#475569" strokeWidth="1.4" />
                <line x1="36" y1="60" x2="484" y2="60" stroke="#475569" strokeWidth="1.4" />
                <path d="M 32 45 Q 147 62 260 44 T 488 45" fill="none" stroke="#0f766e" strokeWidth="2.4" />
                <path d="M 32 52 Q 147 40 260 58 T 488 52" fill="none" stroke="#0f766e" strokeOpacity="0.7" strokeWidth="1.7" />
                {[128, 354].map((px) => (
                  <g key={px}>
                    {[px + 6, px + 14, px + 24, px + 32].map((bx) => (
                      <line key={bx} x1={bx} y1="68" x2={bx} y2="140" stroke="#475569" strokeWidth="1.4" />
                    ))}
                    {[74, 86, 98, 110, 122].map((sy) => (
                      <line key={sy} x1={px + 4} y1={sy} x2={px + 34} y2={sy} stroke="#0f766e" strokeWidth="1.1" strokeOpacity="0.85" />
                    ))}
                  </g>
                ))}
                {Array.from({ length: 24 }, (_, idx) => {
                  const sx = 42 + idx * 19;
                  return <line key={sx} x1={sx} y1="38" x2={sx} y2="62" stroke="#94a3b8" strokeWidth="0.9" />;
                })}
              </g>

              <g clipPath="url(#geo-fb-solid-clip)">
                <rect x="28" y="34" width="464" height="32" rx="3" fill="#cbd5e1" stroke="#334155" strokeWidth="1.4" />
                <rect x="28" y="34" width="464" height="7" rx="2" fill="#94a3b8" />
                <rect x="128" y="66" width="38" height="62" fill="#cbd5e1" stroke="#334155" strokeWidth="1.4" />
                <rect x="354" y="66" width="38" height="62" fill="#cbd5e1" stroke="#334155" strokeWidth="1.4" />
                <rect x="122" y="66" width="50" height="6" fill="#64748b" />
                <rect x="348" y="66" width="50" height="6" fill="#64748b" />
                <rect x="108" y="128" width="78" height="16" rx="2" fill="#94a3b8" stroke="#334155" strokeWidth="1.3" />
                <rect x="334" y="128" width="78" height="16" rx="2" fill="#94a3b8" stroke="#334155" strokeWidth="1.3" />
              </g>

              <line x1={cutX} y1="12" x2={cutX} y2="152" stroke="#0f766e" strokeWidth="2.2" />
              <rect x={cutX - 24} y="6" width="48" height="17" rx="4" fill="#0f766e" />
              <text x={cutX} y="18" textAnchor="middle" fill="#ffffff" fontSize="9" fontFamily="ui-monospace, monospace" fontWeight="700">
                X-RAY
              </text>

              <text x="34" y="24" fill="#64748b" fontSize="9.5" fontFamily="ui-monospace, monospace" fontWeight="600">
                SOLID SHELL
              </text>
              <text x="486" y="24" textAnchor="end" fill="#0f766e" fontSize="9.5" fontFamily="ui-monospace, monospace" fontWeight="600">
                REBAR &amp; PT DUCTS
              </text>
            </svg>

            <div className="geo-fb-slider-row">
              <label htmlFor="geo-fb-xray-range" className="geo-fb-slider-label">
                Section plane
              </label>
              <input
                id="geo-fb-xray-range"
                type="range"
                min={8}
                max={92}
                value={cutPct}
                aria-label="X-Ray cutaway plane"
                className="geo-fb-range"
                onChange={(event) => setCutPct(Number(event.target.value))}
              />
              <span className="geo-fb-slider-val">CUT {cutPct}%</span>
            </div>
          </div>
        </article>

        <article className="geo-fb-cell geo-fb-span-5">
          <div className="geo-fb-cell-top">
            <div>
              <div className="geo-fb-heading-row">
                <span className="geo-fb-icon" aria-hidden="true"><Calculator size={17} /></span>
                <h3>Live preliminary BOQ</h3>
              </div>
              <p>Concrete, steel, rebar and earthwork quantities stay in sync with the model, with adjustable unit rates.</p>
            </div>
          </div>

          <div className="geo-fb-body geo-fb-boq-body">
            <div className="geo-fb-boq-list">
              {boqRows.map((row) => (
                <div key={row.label}>
                  <div className="geo-fb-boq-head">
                    <span>{row.label}</span>
                    <span className="geo-fb-boq-qty">{row.value}</span>
                  </div>
                  <div className="geo-fb-bar-track" aria-hidden="true">
                    <div className="geo-fb-bar-fill" style={{ width: `${row.pct}%` }} />
                  </div>
                </div>
              ))}
            </div>
            <div className="geo-fb-slider-row">
              <label htmlFor="geo-fb-span-range" className="geo-fb-slider-label">
                Concept span
              </label>
              <input
                id="geo-fb-span-range"
                type="range"
                min={60}
                max={180}
                step={20}
                value={spanMeters}
                aria-label="Concept span in meters"
                className="geo-fb-range"
                onChange={(event) => setSpanMeters(Number(event.target.value))}
              />
              <span className="geo-fb-slider-val">{spanMeters} m</span>
            </div>
          </div>
        </article>

        {/* Row 2: Calm Static Reference Lists (6 col + 6 col) */}
        <article className="geo-fb-cell geo-fb-span-6">
          <div className="geo-fb-cell-top">
            <div>
              <div className="geo-fb-heading-row">
                <span className="geo-fb-icon" aria-hidden="true"><Layers size={17} /></span>
                <h3>5-layer structural model</h3>
              </div>
              <p>Foundations, rebar &amp; PT, primary core, decks and envelope. Each layer can be isolated and inspected.</p>
            </div>
          </div>
          <ul className="geo-fb-layer-list">
            {MODEL_LAYERS.map((layer) => (
              <li key={layer.id} className="geo-fb-layer-item">
                <span className="geo-fb-layer-left">
                  <span className="geo-fb-layer-swatch" style={{ background: layer.color }} aria-hidden="true" />
                  <span>{layer.name}</span>
                </span>
                <span className="geo-fb-layer-code">{layer.id}</span>
              </li>
            ))}
          </ul>
        </article>

        <article className="geo-fb-cell geo-fb-span-6">
          <div className="geo-fb-cell-top">
            <div>
              <div className="geo-fb-heading-row">
                <span className="geo-fb-icon" aria-hidden="true"><FileDown size={17} /></span>
                <h3>Revisions &amp; exports</h3>
              </div>
              <p>Saved revisions with full history. Export GLB, PDF reports, CSV BOQ and GeoJSON, plus STEP and IFC4 parts.</p>
            </div>
          </div>
          <div className="geo-fb-body">
            <ol className="geo-fb-rev-list">
              {REVISIONS.map((rev) => (
                <li key={rev.id} className="geo-fb-rev-item" data-latest={Boolean("active" in rev && rev.active)}>
                  <span className="geo-fb-rev-id">{rev.id}</span>
                  <span>{rev.note}</span>
                </li>
              ))}
            </ol>
            <div className="geo-fb-export-row">
              <span className="geo-fb-export-label">Formats</span>
              <div className="geo-fb-format-tags">
                {EXPORTS.map((fmt) => (
                  <span key={fmt} className="geo-fb-format-tag">
                    {fmt}
                  </span>
                ))}
              </div>
            </div>
          </div>
        </article>
      </div>
    </div>
  );
}
