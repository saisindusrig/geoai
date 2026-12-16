"use client";

import React from "react";

export interface ShapeDiagramProps {
  shapeCode: string;
  scheduleDimsMm?: Record<string, number>;
  diameterMm?: number;
  mandrelDiaMm?: number;
  hookAngleDeg?: number | null;
  className?: string;
}

/** Deterministic SVG bar-shape schematic matching BS 8666 / IS 2502 / ISO 3766 / CRSI shape families. */
export function BarShapeDiagramSvg({
  shapeCode,
  scheduleDimsMm = {},
  diameterMm = 16,
  mandrelDiaMm,
  hookAngleDeg,
  className = "h-10 w-24 shrink-0",
}: ShapeDiagramProps) {
  const code = (shapeCode || "00").split(" ")[0].trim();
  const a = Math.round(scheduleDimsMm.A ?? 1000);
  const b = Math.round(scheduleDimsMm.B ?? 300);
  const c = Math.round(scheduleDimsMm.C ?? 300);
  const mandR = Math.round((mandrelDiaMm ?? diameterMm * 4) * 0.5);

  let pathD = "M 10 24 L 110 24";
  let labels: Array<{ text: string; x: number; y: number }> = [{ text: `A=${a}`, x: 60, y: 17 }];

  if (code === "11" || code === "12" || code === "13") {
    pathD = "M 12 36 L 96 36 Q 104 36 104 28 L 104 10";
    labels = [
      { text: `A=${a}`, x: 54, y: 45 },
      { text: `B=${b}`, x: 96, y: 21 },
    ];
  } else if (code === "21") {
    pathD = "M 16 12 L 16 32 Q 16 38 22 38 L 98 38 Q 104 38 104 32 L 104 12";
    labels = [
      { text: `A=${a}`, x: 24, y: 23 },
      { text: `B=${b}`, x: 60, y: 46 },
      { text: `C=${c}`, x: 96, y: 23 },
    ];
  } else if (code === "41") {
    pathD = "M 8 34 L 36 34 L 54 14 L 82 14 L 100 34 L 114 34";
    labels = [
      { text: `A=${a}`, x: 22, y: 43 },
      { text: `B=${b}`, x: 68, y: 10 },
    ];
  } else if (code === "51" || code === "52") {
    const hDeg = Math.round(hookAngleDeg ?? 135);
    pathD = "M 32 18 L 24 10 Q 20 8 20 14 L 20 36 Q 20 40 24 40 L 96 40 Q 100 40 100 36 L 100 12 Q 100 8 96 8 L 24 8 L 16 16";
    labels = [
      { text: `A=${a}`, x: 60, y: 47 },
      { text: `B=${b}`, x: 106, y: 26 },
      { text: `${hDeg}°`, x: 42, y: 22 },
    ];
  } else if (code === "77") {
    pathD = "M 14 28 C 24 8, 36 8, 46 28 C 56 48, 68 8, 78 28 C 88 48, 98 8, 108 28";
    labels = [
      { text: `Ø${b || 400}`, x: 60, y: 12 },
      { text: "HELIX", x: 60, y: 45 },
    ];
  } else if (code !== "00") {
    pathD = "M 10 26 L 44 26 L 62 12 L 108 12";
    labels = [{ text: `A=${a}`, x: 60, y: 42 }];
  }

  return (
    <svg
      viewBox="0 0 120 50"
      className={className}
      role="img"
      aria-label={`Shape code ${code} mandrel radius ${mandR} mm`}
    >
      <rect x="1" y="1" width="118" height="48" rx="4" fill="rgba(15,23,42,0.45)" stroke="rgba(148,163,184,0.28)" />
      <path d={pathD} fill="none" stroke="#38bdf8" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
      {labels.map((lb, idx) => (
        <text
          key={idx}
          x={lb.x}
          y={lb.y}
          fill="#e2e8f0"
          fontSize="8.5"
          fontFamily="ui-monospace, monospace"
          textAnchor="middle"
        >
          {lb.text}
        </text>
      ))}
    </svg>
  );
}

/** Appendix A cross-section callout proving concrete cover is measured to outermost tie/link surface. */
export function AppendixACoverSectionSvg({
  widthMm = 350,
  depthMm = 600,
  coverMm = 40,
  tieDiaMm = 10,
  mainDiaMm = 20,
}: {
  widthMm?: number;
  depthMm?: number;
  coverMm?: number;
  tieDiaMm?: number;
  mainDiaMm?: number;
}) {
  return (
    <svg
      viewBox="0 0 220 120"
      className="h-24 w-full rounded border border-border/70 bg-slate-950/60"
      role="img"
      aria-label={`Appendix A section cover ${coverMm}mm to outermost link surface`}
    >
      {/* Concrete Section */}
      <rect x="20" y="14" width="76" height="92" fill="rgba(148,163,184,0.12)" stroke="#94a3b8" strokeWidth="1.5" />
      {/* Closed Stirrup/Link (outer surface @ coverMm from concrete face) */}
      <rect x="30" y="24" width="56" height="72" rx="4" fill="none" stroke="#f59e0b" strokeWidth="2.5" />
      {/* 135-deg inward seismic hooks */}
      <line x1="31" y1="25" x2="43" y2="37" stroke="#f59e0b" strokeWidth="2" strokeLinecap="round" />
      <line x1="33" y1="23" x2="45" y2="35" stroke="#f59e0b" strokeWidth="2" strokeLinecap="round" />
      {/* Longitudinal corner bars inside tie */}
      <circle cx="36" cy="30" r="3.4" fill="#38bdf8" />
      <circle cx="80" cy="30" r="3.4" fill="#38bdf8" />
      <circle cx="36" cy="90" r="3.4" fill="#38bdf8" />
      <circle cx="80" cy="90" r="3.4" fill="#38bdf8" />
      {/* Cover Dimension Callout */}
      <line x1="20" y1="60" x2="29" y2="60" stroke="#22c55e" strokeWidth="1.5" />
      <text x="106" y="30" fill="#e2e8f0" fontSize="9" fontFamily="ui-monospace, monospace">
        {Math.round(widthMm)} x {Math.round(depthMm)} mm
      </text>
      <text x="106" y="47" fill="#22c55e" fontSize="8.5" fontFamily="ui-monospace, monospace">
        Cover c = {coverMm} mm (outer link)
      </text>
      <text x="106" y="64" fill="#f59e0b" fontSize="8.5" fontFamily="ui-monospace, monospace">
        Link CL = c + Øt/2 = {(coverMm + tieDiaMm * 0.5).toFixed(1)}
      </text>
      <text x="106" y="81" fill="#38bdf8" fontSize="8.5" fontFamily="ui-monospace, monospace">
        Main CL = c + Øt + Øb/2 = {(coverMm + tieDiaMm + mainDiaMm * 0.5).toFixed(1)}
      </text>
      <text x="106" y="98" fill="#cbd5e1" fontSize="8" fontFamily="ui-sans-serif, sans-serif">
        135° seismic hooks lock into core
      </text>
    </svg>
  );
}
