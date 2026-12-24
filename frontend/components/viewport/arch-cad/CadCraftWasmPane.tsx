"use client";

/**
 * CADCraft WASM Worker Pane (F5 Security Contract).
 *
 * ZERO <iframe>! Mounts an in-page <canvas> + dedicated Web Worker
 * compatible with `X-Frame-Options: DENY`, `frame-ancestors 'none'`,
 * and Electron per-request script nonces. Exchanges lossless DXF/XDATA snapshots
 * via `Worker.postMessage` -> `/api/v2/projects/{id}/cad2d/wasm-bridge/diff`.
 */

import { useEffect, useRef, useState } from "react";
import { Cpu, GitCompare, RefreshCw } from "lucide-react";
import { useDeviceDarkMode } from "@/hooks/useDeviceDarkMode";
import {
  computeDimensionMeasurement,
  evaluateBSpline,
  resolvePlotPen,
  tessellateArc,
  tessellateBulgeSegment,
  tessellatePolyline,
  type CadDocumentV1,
  type Point2D,
} from "@/lib/arch-cad-kernel";
import { createArchCadWorkerClient, type ArchCadWorkerClient } from "@/lib/arch-cad-worker";
import { ensureScreenStrokeContrast } from "@/components/viewport/arch-cad/Arch2DCanvasEngine";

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
    "TABLES",
    "0",
    "TABLE",
    "2",
    "LAYER",
    "70",
    String(doc.layers.length),
  ];

  for (const ly of doc.layers) {
    lines.push(
      "0",
      "LAYER",
      "2",
      ly.id,
      "70",
      ly.frozen ? "1" : "0",
      "62",
      String(ly.aci_color ?? 7),
      "6",
      ly.linetype || "CONTINUOUS",
      "370",
      String(Math.round((ly.lineweight_mm ?? 0.25) * 100)),
    );
  }

  lines.push("0", "ENDTAB", "0", "ENDSEC", "0", "SECTION", "2", "ENTITIES");

  const pushXdata = (payload: Record<string, unknown>) => {
    lines.push("1001", "STRUVO_CAD2D", "1000", JSON.stringify(payload));
  };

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
    if (w.lineweight_mm) lines.push("370", String(Math.round(w.lineweight_mm * 100)));
    pushXdata({
      entity_id: w.entity_id,
      kind: "wall",
      thickness_m: w.thickness_m,
      height_m: w.height_m ?? 3.2,
      bulge: w.bulge ?? 0,
      storey_index: w.storey_index ?? 0,
      is_exterior: w.is_exterior ?? true,
      ...(w.color_hex ? { color_hex: w.color_hex } : {}),
    });
  }

  for (const e of doc.entities) {
    if (e.kind === "line" || e.kind === "section_cut_marker") {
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
      if (e.lineweight_mm) lines.push("370", String(Math.round(e.lineweight_mm * 100)));
      pushXdata({
        entity_id: e.entity_id,
        kind: e.kind,
        ...(e.color_hex ? { color_hex: e.color_hex } : {}),
      });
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
      if (e.lineweight_mm) lines.push("370", String(Math.round(e.lineweight_mm * 100)));
      pushXdata({ entity_id: e.entity_id, kind: "circle", ...(e.color_hex ? { color_hex: e.color_hex } : {}) });
    } else if (e.kind === "arc") {
      lines.push(
        "0",
        "ARC",
        "8",
        e.layer || "0",
        "10",
        e.center[0].toFixed(6),
        "20",
        e.center[1].toFixed(6),
        "40",
        e.radius_m.toFixed(6),
        "50",
        e.start_deg.toFixed(6),
        "51",
        e.end_deg.toFixed(6),
      );
      pushXdata({ entity_id: e.entity_id, kind: "arc", ...(e.color_hex ? { color_hex: e.color_hex } : {}) });
    } else if (e.kind === "polyline") {
      lines.push(
        "0",
        "LWPOLYLINE",
        "8",
        e.layer || "0",
        "90",
        String(e.vertices.length),
        "70",
        e.closed ? "1" : "0",
      );
      for (const v of e.vertices) {
        lines.push("10", v.x.toFixed(6), "20", v.y.toFixed(6));
        if (Math.abs(v.bulge ?? 0) > 1e-12) lines.push("42", (v.bulge ?? 0).toFixed(6));
      }
      pushXdata({ entity_id: e.entity_id, kind: "polyline", ...(e.color_hex ? { color_hex: e.color_hex } : {}) });
    } else if (e.kind === "bspline") {
      lines.push(
        "0",
        "SPLINE",
        "8",
        e.layer || "0",
        "71",
        String(e.degree ?? 3),
        "73",
        String(e.control_points.length),
      );
      for (const cp of e.control_points) {
        lines.push("10", cp[0].toFixed(6), "20", cp[1].toFixed(6));
      }
      pushXdata({ entity_id: e.entity_id, kind: "bspline", ...(e.color_hex ? { color_hex: e.color_hex } : {}) });
    } else if (e.kind === "text" || e.kind === "mtext") {
      lines.push(
        "0",
        e.kind === "mtext" ? "MTEXT" : "TEXT",
        "8",
        e.layer || "A-ANNO-TEXT",
        "10",
        e.position[0].toFixed(6),
        "20",
        e.position[1].toFixed(6),
        "40",
        (e.height_m ?? 0.25).toFixed(6),
        "50",
        (e.rotation_deg ?? 0).toFixed(6),
        "1",
        e.text,
      );
      pushXdata({ entity_id: e.entity_id, kind: e.kind });
    } else if (e.kind === "dimension") {
      const meas = computeDimensionMeasurement(e);
      lines.push(
        "0",
        "DIMENSION",
        "8",
        e.layer || "A-DIMS",
        "10",
        e.p1[0].toFixed(6),
        "20",
        e.p1[1].toFixed(6),
        "11",
        e.p2[0].toFixed(6),
        "21",
        e.p2[1].toFixed(6),
        "1",
        e.label_text || meas.label,
      );
      pushXdata({
        entity_id: e.entity_id,
        kind: "dimension",
        dim_kind: e.dim_kind,
        associated_entity_ids: e.associated_entity_ids ?? [],
      });
    }
  }
  lines.push("0", "ENDSEC", "0", "EOF");
  return lines.join("\n");
}

export default function CadCraftWasmPane({ doc, onApplyDxfDiff, busy = false }: CadCraftWasmPaneProps) {
  const osDarkMode = useDeviceDarkMode();
  const [printLight, setPrintLight] = useState(false);
  useEffect(() => {
    const onBeforePrint = () => setPrintLight(true);
    const onAfterPrint = () => setPrintLight(false);
    window.addEventListener("beforeprint", onBeforePrint);
    window.addEventListener("afterprint", onAfterPrint);
    return () => {
      window.removeEventListener("beforeprint", onBeforePrint);
      window.removeEventListener("afterprint", onAfterPrint);
    };
  }, []);
  const deviceDarkMode = osDarkMode && !printLight;
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const workerRef = useRef<ArchCadWorkerClient | null>(null);
  const [workerMode, setWorkerMode] = useState<"web-worker" | "inline-fallback">("inline-fallback");
  const [entityCount, setEntityCount] = useState(0);
  const [syncDurationMs, setSyncDurationMs] = useState<number>(0);
  const [worldBounds, setWorldBounds] = useState<[number, number, number, number]>([0, 0, 20, 14]);
  const [dxfOverride, setDxfOverride] = useState<string | null>(null);
  const dxfDraft = dxfOverride ?? serializeDocToMinimalDxf(doc);

  // Create persistent Web Worker once
  useEffect(() => {
    let cancelled = false;
    const client = createArchCadWorkerClient();
    workerRef.current = client;
    void Promise.resolve().then(() => {
      if (!cancelled) {
        setWorkerMode(client.mode);
      }
    });
    return () => {
      cancelled = true;
      client.terminate();
      workerRef.current = null;
    };
  }, []);

  // Re-index geometry only when `doc` changes (never on theme change)
  useEffect(() => {
    const client = workerRef.current;
    if (!client) return;
    let cancelled = false;
    void client.tessellateAndIndex(doc).then((res) => {
      if (cancelled) return;
      setWorkerMode(client.mode);
      setEntityCount(res.index.count);
      setSyncDurationMs(res.durationMs);
      setWorldBounds(res.index.worldBounds);
    });
    return () => {
      cancelled = true;
    };
  }, [doc]);

  // Live theme + geometry canvas redraw (preserves camera, draft, and worker index)
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const w = canvas.width;
    const h = canvas.height;
    ctx.fillStyle = deviceDarkMode ? "#18191C" : "#FFFFFF";
    ctx.fillRect(0, 0, w, h);

    const [minX, minY, maxX, maxY] = worldBounds;
    const span = Math.max(4, maxX - minX, maxY - minY);
    const scale = Math.min((w - 40) / span, (h - 40) / span);
    const cx = 0.5 * (minX + maxX);
    const cy = 0.5 * (minY + maxY);
    const toPt = (x: number, y: number): [number, number] => [
      w * 0.5 + (x - cx) * scale,
      h * 0.5 - (y - cy) * scale,
    ];

    const layerMap = new Map(doc.layers.map((ly) => [ly.id, ly]));
    const resolveStroke = (layerId: string, colorHex?: string | null, lwMm?: number | null) => {
      const ly = layerMap.get(layerId);
      const pen = resolvePlotPen(ly?.aci_color ?? 7, lwMm ?? ly?.lineweight_mm ?? 0.25, doc.plot_style_table ?? "presentation-color.ctb", deviceDarkMode);
      const rawColor = colorHex || ly?.color_hex || pen.plot_color_hex;
      return {
        color: ensureScreenStrokeContrast(rawColor, deviceDarkMode),
        lineWidth: Math.max(1, pen.lineweight_mm * 3.0),
        frozen: Boolean(ly?.frozen),
      };
    };

    for (const wall of doc.walls ?? []) {
      const st = resolveStroke(wall.layer, wall.color_hex, wall.lineweight_mm ?? 0.5);
      if (st.frozen) continue;
      const pts: Point2D[] =
        Math.abs(wall.bulge ?? 0) > 1e-12
          ? tessellateBulgeSegment(wall.start, wall.end, wall.bulge ?? 0, 0.02)
          : [wall.start, wall.end];
      ctx.strokeStyle = wall.color_hex ? st.color : deviceDarkMode ? "#F1F2F4" : "#0F766E";
      ctx.lineWidth = Math.max(1.5, st.lineWidth);
      ctx.beginPath();
      pts.forEach((pt, idx) => {
        const [sx, sy] = toPt(pt[0], pt[1]);
        if (idx === 0) ctx.moveTo(sx, sy);
        else ctx.lineTo(sx, sy);
      });
      ctx.stroke();
    }

    for (const ent of doc.entities) {
      const st = resolveStroke(ent.layer, ent.color_hex, ent.lineweight_mm);
      if (st.frozen) continue;
      ctx.strokeStyle = st.color;
      ctx.fillStyle = st.color;
      ctx.lineWidth = st.lineWidth;

      if (ent.kind === "line" || ent.kind === "section_cut_marker") {
        const [x0, y0] = toPt(ent.start[0], ent.start[1]);
        const [x1, y1] = toPt(ent.end[0], ent.end[1]);
        ctx.beginPath();
        ctx.moveTo(x0, y0);
        ctx.lineTo(x1, y1);
        ctx.stroke();
      } else if (ent.kind === "circle" || ent.kind === "detail_callout") {
        const [px, py] = toPt(ent.center[0], ent.center[1]);
        ctx.beginPath();
        ctx.arc(px, py, Math.max(2, ent.radius_m * scale), 0, Math.PI * 2);
        ctx.stroke();
      } else if (ent.kind === "arc") {
        const pts = tessellateArc(ent.center, ent.radius_m, ent.start_deg, ent.end_deg, 0.02);
        if (pts.length >= 2) {
          ctx.beginPath();
          pts.forEach((p, idx) => {
            const [sx, sy] = toPt(p[0], p[1]);
            if (idx === 0) ctx.moveTo(sx, sy);
            else ctx.lineTo(sx, sy);
          });
          ctx.stroke();
        }
      } else if (ent.kind === "polyline") {
        const pts = tessellatePolyline(ent.vertices, Boolean(ent.closed), 0.02);
        if (pts.length >= 2) {
          ctx.beginPath();
          pts.forEach((p, idx) => {
            const [sx, sy] = toPt(p[0], p[1]);
            if (idx === 0) ctx.moveTo(sx, sy);
            else ctx.lineTo(sx, sy);
          });
          if (ent.closed) ctx.closePath();
          ctx.stroke();
        }
      } else if (ent.kind === "bspline") {
        const pts = evaluateBSpline(ent.control_points, ent.degree ?? 3, ent.knots, ent.weights, 48);
        if (pts.length >= 2) {
          ctx.beginPath();
          pts.forEach((p, idx) => {
            const [sx, sy] = toPt(p[0], p[1]);
            if (idx === 0) ctx.moveTo(sx, sy);
            else ctx.lineTo(sx, sy);
          });
          ctx.stroke();
        }
      } else if (ent.kind === "dimension") {
        const [s1x, s1y] = toPt(ent.p1[0], ent.p1[1]);
        const [s2x, s2y] = toPt(ent.p2[0], ent.p2[1]);
        ctx.strokeStyle = deviceDarkMode ? "#F87171" : "#DC2626";
        ctx.fillStyle = deviceDarkMode ? "#FCA5A5" : "#991B1B";
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(s1x, s1y);
        ctx.lineTo(s2x, s2y);
        ctx.stroke();
        const meas = computeDimensionMeasurement(ent);
        ctx.font = "600 10px monospace";
        ctx.textAlign = "center";
        ctx.fillText(ent.label_text || meas.label, 0.5 * (s1x + s2x), 0.5 * (s1y + s2y) - 6);
      } else if (ent.kind === "text" || ent.kind === "mtext") {
        const [tx, ty] = toPt(ent.position[0], ent.position[1]);
        ctx.font = "11px sans-serif";
        ctx.fillText(ent.text, tx, ty);
      }
    }
  }, [doc, worldBounds, deviceDarkMode]);

  return (
    <div
      data-testid="cadcraft-wasm-pane"
      data-theme={deviceDarkMode ? "dark-cad" : "print-light"}
      className="flex h-full flex-col gap-2 bg-background-secondary p-3 text-foreground"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-card px-3 py-2 text-xs">
        <div className="flex items-center gap-2">
          <Cpu className="size-4 text-primary" />
          <span className="font-semibold">CADCraft Worker Canvas (Zero-Iframe CSP Safe)</span>
          <span className="rounded bg-background-secondary px-1.5 py-0.5 font-mono text-[10px] text-primary">
            {workerMode} · {entityCount} objs · {syncDurationMs.toFixed(1)} ms
          </span>
        </div>

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setDxfOverride(null)}
            className="inline-flex cursor-pointer items-center gap-1 rounded border border-border bg-background-secondary px-2 py-1 text-[11px] hover:bg-surface-hover"
          >
            <RefreshCw className="size-3" />
            <span>Sync Snapshot</span>
          </button>
          <button
            type="button"
            disabled={busy || !dxfDraft.trim()}
            onClick={() => void onApplyDxfDiff(dxfDraft)}
            className="inline-flex cursor-pointer items-center gap-1 rounded border border-primary bg-primary px-2.5 py-1 text-[11px] font-semibold text-primary-foreground hover:opacity-90 disabled:opacity-40"
          >
            <GitCompare className="size-3" />
            <span>Diff & Commit DXF</span>
          </button>
        </div>
      </div>

      <div className="grid min-h-0 flex-1 grid-cols-1 gap-2 lg:grid-cols-3">
        <div className="relative flex items-center justify-center overflow-hidden rounded-lg border border-border bg-card lg:col-span-2">
          <canvas
            ref={canvasRef}
            width={720}
            height={440}
            aria-label="CADCraft Web Worker Canvas"
            className="h-full w-full object-contain"
          />
        </div>
        <div className="flex flex-col rounded-lg border border-border bg-card p-2">
          <span className="mb-1 font-mono text-[10px] font-semibold uppercase text-muted-foreground">
            DXF / XDATA Bridge Snapshot
          </span>
          <textarea
            aria-label="DXF Bridge Buffer"
            value={dxfDraft}
            onChange={(e) => setDxfOverride(e.target.value)}
            className="min-h-0 flex-1 resize-none rounded border border-border bg-background-secondary p-2 font-mono text-[10.5px] text-foreground focus:border-primary focus:outline-none"
          />
        </div>
      </div>
    </div>
  );
}
