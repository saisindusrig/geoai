"use client";

/**
 * CADCraft WASM Worker Pane (F5 Security Contract).
 *
 * ZERO <iframe>! Mounts an in-page <canvas> + dedicated Web Worker
 * compatible with `X-Frame-Options: DENY`, `frame-ancestors 'none'`,
 * and Electron per-request script nonces. Exchanges DXF/XDATA snapshots
 * via `Worker.postMessage` -> `/api/v2/projects/{id}/cad2d/wasm-bridge/diff`.
 */

import { useEffect, useRef, useState } from "react";
import { Cpu, GitCompare, RefreshCw } from "lucide-react";
import { useDeviceDarkMode } from "@/hooks/useDeviceDarkMode";
import type { CadDocumentV1 } from "@/lib/arch-cad-kernel";
import { createArchCadWorkerClient } from "@/lib/arch-cad-worker";

export interface CadCraftWasmPaneProps {
  doc: CadDocumentV1;
  onApplyDxfDiff: (dxfText: string) => Promise<void>;
  busy?: boolean;
}

export function serializeDocToMinimalDxf(doc: CadDocumentV1): string {
  const lines: string[] = [
    "0",
    "SECTION",
    "2",
    "HEADER",
    "9",
    "$INSUNITS",
    "70",
    "6",
    "0",
    "ENDSEC",
    "0",
    "SECTION",
    "2",
    "ENTITIES",
  ];

  for (const w of doc.walls ?? []) {
    lines.push(
      "0",
      "LINE",
      "8",
      w.layer || "A-WALL",
      "10",
      w.start[0].toFixed(6),
      "20",
      w.start[1].toFixed(6),
      "11",
      w.end[0].toFixed(6),
      "21",
      w.end[1].toFixed(6),
    );
  }
  for (const e of doc.entities) {
    if (e.kind === "line") {
      lines.push(
        "0",
        "LINE",
        "8",
        e.layer || "0",
        "10",
        e.start[0].toFixed(6),
        "20",
        e.start[1].toFixed(6),
        "11",
        e.end[0].toFixed(6),
        "21",
        e.end[1].toFixed(6),
      );
    } else if (e.kind === "circle") {
      lines.push(
        "0",
        "CIRCLE",
        "8",
        e.layer || "0",
        "10",
        e.center[0].toFixed(6),
        "20",
        e.center[1].toFixed(6),
        "40",
        e.radius_m.toFixed(6),
      );
    }
  }
  lines.push("0", "ENDSEC", "0", "EOF");
  return lines.join("\n");
}

export default function CadCraftWasmPane({ doc, onApplyDxfDiff, busy = false }: CadCraftWasmPaneProps) {
  const deviceDarkMode = useDeviceDarkMode();
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [workerMode, setWorkerMode] = useState<"web-worker" | "inline-fallback">("inline-fallback");
  const [entityCount, setEntityCount] = useState(0);
  const [syncDurationMs, setSyncDurationMs] = useState<number>(0);
  const [dxfOverride, setDxfOverride] = useState<string | null>(null);
  const dxfDraft = dxfOverride ?? serializeDocToMinimalDxf(doc);

  useEffect(() => {
    const client = createArchCadWorkerClient();
    let cancelled = false;

    void client.tessellateAndIndex(doc).then((res) => {
      if (cancelled) return;
      setWorkerMode(client.mode);
      setEntityCount(res.index.count);
      setSyncDurationMs(res.durationMs);

      const canvas = canvasRef.current;
      if (!canvas) return;
      const ctx = canvas.getContext("2d");
      if (!ctx) return;

      const w = canvas.width;
      const h = canvas.height;
      ctx.fillStyle = deviceDarkMode ? "#18191C" : "#FFFFFF";
      ctx.fillRect(0, 0, w, h);

      const [minX, minY, maxX, maxY] = res.index.worldBounds;
      const span = Math.max(4, maxX - minX, maxY - minY);
      const scale = Math.min((w - 40) / span, (h - 40) / span);
      const cx = 0.5 * (minX + maxX);
      const cy = 0.5 * (minY + maxY);
      const toPt = (x: number, y: number): [number, number] => [
        w * 0.5 + (x - cx) * scale,
        h * 0.5 - (y - cy) * scale,
      ];

      ctx.strokeStyle = deviceDarkMode ? "#FFFFFF" : "#0F766E";
      ctx.lineWidth = 1.5;
      for (const wall of doc.walls ?? []) {
        const [x0, y0] = toPt(wall.start[0], wall.start[1]);
        const [x1, y1] = toPt(wall.end[0], wall.end[1]);
        ctx.beginPath();
        ctx.moveTo(x0, y0);
        ctx.lineTo(x1, y1);
        ctx.stroke();
      }
      ctx.strokeStyle = deviceDarkMode ? "#B8C0CC" : "#475569";
      ctx.lineWidth = 1;
      for (const ent of doc.entities) {
        if (ent.kind === "line") {
          const [x0, y0] = toPt(ent.start[0], ent.start[1]);
          const [x1, y1] = toPt(ent.end[0], ent.end[1]);
          ctx.beginPath();
          ctx.moveTo(x0, y0);
          ctx.lineTo(x1, y1);
          ctx.stroke();
        } else if (ent.kind === "circle") {
          const [px, py] = toPt(ent.center[0], ent.center[1]);
          ctx.beginPath();
          ctx.arc(px, py, Math.max(2, ent.radius_m * scale), 0, Math.PI * 2);
          ctx.stroke();
        }
      }
    });

    return () => {
      cancelled = true;
      client.terminate();
    };
  }, [doc, deviceDarkMode]);

  return (
    <div
      data-testid="cadcraft-wasm-pane"
      className="flex h-full flex-col gap-2 bg-[#F8FAFC] p-3 text-[#0F172A] dark:bg-[#18191C] dark:text-[#F1F2F4]"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs dark:border-[#383C44] dark:bg-[#25272B]">
        <div className="flex items-center gap-2">
          <Cpu className="size-4 text-[#0F766E] dark:text-white" />
          <span className="font-semibold">CADCraft Worker Canvas (Zero-Iframe CSP Safe)</span>
          <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-[#0F766E] dark:bg-white/12 dark:text-white">
            {workerMode} · {entityCount} objs · {syncDurationMs.toFixed(1)} ms
          </span>
        </div>

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setDxfOverride(null)}
            className="inline-flex items-center gap-1 rounded border border-slate-200 bg-slate-50 px-2 py-1 text-[11px] hover:bg-slate-100 dark:border-[#4A505A] dark:bg-[#18191C] dark:hover:bg-[#2E3137]"
          >
            <RefreshCw className="size-3" />
            <span>Sync Snapshot</span>
          </button>
          <button
            type="button"
            disabled={busy || !dxfDraft.trim()}
            onClick={() => void onApplyDxfDiff(dxfDraft)}
            className="inline-flex items-center gap-1 rounded border border-[#0F766E] bg-[#0F766E] px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-[#115E59] disabled:opacity-40 dark:border-white dark:bg-white dark:text-[#18191C] dark:hover:bg-[#E5E7EB]"
          >
            <GitCompare className="size-3" />
            <span>Diff & Commit DXF</span>
          </button>
        </div>
      </div>

      <div className="grid min-h-0 flex-1 grid-cols-1 gap-2 lg:grid-cols-3">
        <div className="relative flex items-center justify-center overflow-hidden rounded-lg border border-slate-200 bg-white lg:col-span-2 dark:border-[#383C44] dark:bg-[#18191C]">
          <canvas
            ref={canvasRef}
            width={720}
            height={440}
            aria-label="CADCraft Web Worker Canvas"
            className="h-full w-full object-contain"
          />
        </div>
        <div className="flex flex-col rounded-lg border border-slate-200 bg-white p-2 dark:border-[#383C44] dark:bg-[#25272B]">
          <span className="mb-1 font-mono text-[10px] font-semibold uppercase text-slate-500 dark:text-[#B8C0CC]">
            DXF / XDATA Bridge Snapshot
          </span>
          <textarea
            aria-label="DXF Bridge Buffer"
            value={dxfDraft}
            onChange={(e) => setDxfOverride(e.target.value)}
            className="min-h-0 flex-1 resize-none rounded border border-slate-200 bg-slate-50 p-2 font-mono text-[10.5px] text-slate-900 focus:border-[#0F766E] focus:outline-none dark:border-[#383C44] dark:bg-[#18191C] dark:text-white dark:focus:border-white"
          />
        </div>
      </div>
    </div>
  );
}
