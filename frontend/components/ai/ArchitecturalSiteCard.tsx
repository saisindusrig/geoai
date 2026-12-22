"use client";

import type { ArchitectureMassingOption, ToolResult } from "@/lib/site-assistant";

type Props = {
  result: ToolResult;
  busy: boolean;
  onSelectPrompt: (prompt: string) => void;
};

function sideToAngleDeg(side?: string): number | null {
  switch ((side || "").toUpperCase()) {
    case "N":
      return 0;
    case "E":
      return 90;
    case "S":
      return 180;
    case "W":
      return 270;
    default:
      return null;
  }
}

export default function ArchitecturalSiteCard({ result, busy, onSelectPrompt }: Props) {
  const core = result.coreElements || {};
  const synth = result.synthesis || {};
  const env = (core.buildableEnvelope || {}) as Record<string, unknown>;
  const solar = (core.solarGeometry || {}) as Record<string, unknown>;
  const topo = (core.topographyWatershed || {}) as Record<string, unknown>;
  const clim = (core.climateMicroclimate || {}) as Record<string, unknown>;
  const loc = (core.locationContext || {}) as Record<string, unknown>;
  const audits = result.mistakesAudit || [];
  const boundaries = result.evidenceBoundaries || [];
  const diagram = result.diagramData;
  const options = (result.options || []) as ArchitectureMassingOption[];

  const halfExtent = Math.max(8, Number(diagram?.halfExtentM || 20));
  const scale = 42 / halfExtent;
  const toPts = (ring?: [number, number][]) =>
    (ring || []).map(([x, y]) => `${(x * scale).toFixed(1)},${(-y * scale).toFixed(1)}`).join(" ");

  const downAz = Number(diagram?.downslopeBearingDeg ?? 0);
  const downRad = (downAz * Math.PI) / 180;
  const downX = Math.sin(downRad) * 28;
  const downY = -Math.cos(downRad) * 28;

  const sunAz = Number(diagram?.winterNoonAzimuthDeg ?? 180);
  const sunRad = (sunAz * Math.PI) / 180;
  const sunX = Math.sin(sunRad) * 46;
  const sunY = -Math.cos(sunRad) * 46;

  const axisDeg = Number(diagram?.optimalSolarAxisDeg ?? 0);
  const frontAngle = sideToAngleDeg(diagram?.primaryFrontageSide || synth.primaryEntrySide);

  return (
    <div className="assistant-arch-card" aria-label="Architectural Site Analysis and Synthesis">
      <div className="assistant-arch-header">
        <strong>Architectural Site Analysis &amp; Synthesis</strong>
        <div className="assistant-metric-strip">
          {typeof env.netBuildableAreaSqm === "number" && (
            <span className="assistant-metric-pill">
              Buildable {env.netBuildableAreaSqm} m² ({Math.round(100 - Number(env.setbackLossPct || 0))}%)
            </span>
          )}
          {typeof synth.optimalOrientationDeg === "number" && (
            <span className="assistant-metric-pill">
              Solar Axis {synth.optimalOrientationDeg >= 0 ? "+" : ""}
              {synth.optimalOrientationDeg}°
            </span>
          )}
          {typeof topo.effectiveSlopePct === "number" && (
            <span className="assistant-metric-pill">
              Slope {topo.effectiveSlopePct}% → {String(topo.downslopeDirection || "flat")}
            </span>
          )}
        </div>
      </div>

      {diagram && (
        <div className="assistant-arch-diagram-row">
          <svg
            viewBox="-58 -58 116 116"
            className="assistant-arch-svg"
            role="img"
            aria-label="Site parcel solar, slope, setback, and frontage compass"
          >
            <defs>
              <marker id="arch-slope-arrow" viewBox="0 0 6 6" refX="4.5" refY="3" markerWidth="4.5" markerHeight="4.5" orient="auto">
                <path d="M0,0 L6,3 L0,6 Z" fill="#0284c7" />
              </marker>
            </defs>
            <circle cx="0" cy="0" r="50" fill="none" stroke="currentColor" strokeOpacity="0.14" strokeWidth="0.6" strokeDasharray="2 2" />
            <text x="0" y="-51.5" textAnchor="middle" fontSize="5" fontWeight="700" fill="currentColor" opacity="0.65">N</text>
            <text x="52.5" y="1.5" textAnchor="middle" fontSize="4.5" fill="currentColor" opacity="0.55">E</text>
            <text x="0" y="55" textAnchor="middle" fontSize="4.5" fill="currentColor" opacity="0.55">S</text>
            <text x="-52.5" y="1.5" textAnchor="middle" fontSize="4.5" fill="currentColor" opacity="0.55">W</text>

            {diagram.parcelPolygonEnu && diagram.parcelPolygonEnu.length >= 3 && (
              <polygon points={toPts(diagram.parcelPolygonEnu)} fill="#64748b14" stroke="#64748b" strokeWidth="1.2" />
            )}
            {diagram.buildablePolygonEnu && diagram.buildablePolygonEnu.length >= 3 && (
              <polygon points={toPts(diagram.buildablePolygonEnu)} fill="#10b98124" stroke="#059669" strokeWidth="1.2" strokeDasharray="3 1.5" />
            )}
            {(diagram.treeCirclesEnu || []).map(([tx, ty, tr], idx) => (
              <circle key={idx} cx={tx * scale} cy={-ty * scale} r={Math.max(2.2, tr * scale)} fill="#16a34a33" stroke="#15803d" strokeWidth="0.8" />
            ))}
            <line
              x1={-Math.cos((axisDeg * Math.PI) / 180) * 32}
              y1={Math.sin((axisDeg * Math.PI) / 180) * 32}
              x2={Math.cos((axisDeg * Math.PI) / 180) * 32}
              y2={-Math.sin((axisDeg * Math.PI) / 180) * 32}
              stroke="#d97706"
              strokeWidth="0.9"
              strokeDasharray="2 1.5"
            />
            {Number(topo.effectiveSlopePct || 0) >= 0.8 && (
              <line x1="0" y1="0" x2={downX} y2={downY} stroke="#0284c7" strokeWidth="1.4" markerEnd="url(#arch-slope-arrow)" />
            )}
            {frontAngle !== null && (
              <line
                x1={Math.sin(((frontAngle - 35) * Math.PI) / 180) * 44}
                y1={-Math.cos(((frontAngle - 35) * Math.PI) / 180) * 44}
                x2={Math.sin(((frontAngle + 35) * Math.PI) / 180) * 44}
                y2={-Math.cos(((frontAngle + 35) * Math.PI) / 180) * 44}
                stroke="#f59e0b"
                strokeWidth="2.4"
                strokeLinecap="round"
              />
            )}
            <circle cx={sunX} cy={sunY} r="3.2" fill="#f59e0b" />
          </svg>
          <div className="assistant-arch-legend">
            <div><span className="swatch swatch-buildable" /> Eroded Setback Envelope</div>
            <div><span className="swatch swatch-road" /> Frontage ({synth.primaryEntrySide || "S"}) · Core ({synth.serviceCoreSide || "W"})</div>
            <div><span className="swatch swatch-sun" /> Winter Noon Sun ({String((solar.winterSolstice as Record<string, unknown> | undefined)?.noonAltitudeDeg ?? "?")}°)</div>
            <div><span className="swatch swatch-slope" /> Downslope Runoff ({String(topo.downslopeDirection || "flat")})</div>
            <div><span className="swatch swatch-tree" /> {String(loc.treesInsideParcel ?? 0)} On-Site Tree(s) TPZ</div>
            <div className="text-muted-foreground pt-0.5">Climate: {String(clim.climateRegime || "MODEL").replaceAll("_", " ")}</div>
          </div>
        </div>
      )}

      {Array.isArray(synth.designDirectives) && synth.designDirectives.length > 0 && (
        <ul className="assistant-arch-directives">
          {synth.designDirectives.map((dir, i) => (
            <li key={i}>{dir}</li>
          ))}
        </ul>
      )}

      {audits.length > 0 && (
        <details className="assistant-arch-audit" open>
          <summary>Common Mistakes Audit ({audits.filter(a => a.status !== "PASS").length} flags across {audits.length} checks)</summary>
          <ul>
            {audits.map((item) => (
              <li key={item.id} className={`audit-row audit-${item.status.toLowerCase()}`}>
                <span className="audit-badge">{item.status}</span>
                <div className="min-w-0">
                  <strong>{item.title}</strong>
                  <span>{item.finding}: {item.remediation}</span>
                </div>
              </li>
            ))}
          </ul>
        </details>
      )}

      {boundaries.length > 0 && (
        <details className="assistant-arch-unknown rounded-lg border border-amber-500/30 bg-amber-500/10 p-2 text-[11px]">
          <summary className="cursor-pointer font-semibold text-amber-900 dark:text-[#FDE68A]">
            Field Evidence Boundaries ({boundaries.filter((b) => String(b.status).toUpperCase().includes("UNKNOWN") || String(b.status).toUpperCase().includes("PREVIEW")).length || boundaries.length} unverified)
          </summary>
          <div className="mt-1.5 flex flex-wrap gap-1.5">
            {boundaries.map((b, idx) => {
              const readableField = String(b.field || "")
                .replaceAll("_", " ")
                .toLowerCase()
                .replace(/\b\w/g, (ch) => ch.toUpperCase());
              const statusText = String(b.status || "UNKNOWN");
              return (
                <span
                  key={`${b.field}:${idx}`}
                  data-boundary-status={statusText}
                  title={b.rule || statusText}
                  className="inline-flex items-center gap-1 rounded-md border border-amber-500/30 bg-background/90 px-1.5 py-0.5 text-[10px] text-foreground"
                >
                  <span className="font-medium">{readableField}</span>
                  <span className="rounded bg-amber-500/15 px-1 py-0.2 font-mono text-[9px] text-amber-900 dark:text-[#FDE68A]">
                    {statusText}
                  </span>
                </span>
              );
            })}
          </div>
        </details>
      )}

      {options.length > 0 && (
        <div className="assistant-tradeoff-studio">
          {options.map((opt) => (
            <div key={opt.massingStyle} className="assistant-tradeoff-card">
              <div className="assistant-tradeoff-head">
                <strong>{opt.label}</strong>
                <div className="flex items-center gap-1">
                  {typeof opt.solarAlignmentScore === "number" && (
                    <span className="assistant-metric-pill">Solar {opt.solarAlignmentScore}/100</span>
                  )}
                  {typeof opt.frontageFitScore === "number" && (
                    <span className="assistant-metric-pill">Entry {opt.frontageFitScore}/100</span>
                  )}
                </div>
              </div>
              <p className="assistant-tradeoff-spec">
                {opt.totalFloors}F · {opt.footprintWidthM}×{opt.footprintDepthM}m · FAR {opt.far} · Cov {opt.coveragePct}% · Bearing {opt.facadeBearingDeg}°
              </p>
              <p className="assistant-tradeoff-note">{opt.bestFor}</p>
              {opt.generatePrompt && (
                <button
                  type="button"
                  disabled={busy}
                  className="assistant-tradeoff-cta"
                  onClick={() => onSelectPrompt(opt.generatePrompt!)}
                >
                  Build Option in 3D
                </button>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
