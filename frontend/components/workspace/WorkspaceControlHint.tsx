"use client";

import { useState, type ReactNode } from "react";
import { createPortal } from "react-dom";

/** Native titles handle pointer hints. Give keyboard focus the same visible context. */
export default function WorkspaceControlHint({ label, side, children }: {
  label: string;
  side: "left" | "right";
  children: ReactNode;
}) {
  const [position, setPosition] = useState<{ top: number; left?: number; right?: number } | null>(null);
  return <span className="block shrink-0" title={label}
    onFocus={event => {
      if (!event.target.matches(":focus-visible")) return;
      const rect = event.currentTarget.getBoundingClientRect();
      setPosition({
        top: Math.min(innerHeight - 24, Math.max(24, rect.top + rect.height / 2)),
        ...(side === "right" ? { left: rect.right + 8 } : { right: innerWidth - rect.left + 8 }),
      });
    }}
    onBlur={() => setPosition(null)}
    onKeyDown={event => {
      if (event.key === "Escape") setPosition(null);
    }}
  >
    {children}
    {position && createPortal(
      <span aria-hidden="true" className="pointer-events-none fixed z-[200] max-w-64 -translate-y-1/2 rounded-lg border border-white/15 bg-slate-900 px-2.5 py-1.5 text-xs leading-snug text-white shadow-lg" style={position}>{label}</span>,
      document.body,
    )}
  </span>;
}
