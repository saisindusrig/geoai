"use client";

import { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ChevronRight,
  Crosshair,
  Layers,
  Link2,
  Lock,
  ShieldCheck,
} from "lucide-react";
import {
  compute2DCodeSummary,
  type CadDocumentV1,
  type CadSheetSpec,
  type Point2D,
} from "@/lib/arch-cad-kernel";
import type { Cad2DBimSyncPreviewResponse, CadLockRecord } from "@/lib/cad2d-api";
import { cn } from "@/lib/utils";

export interface Arch2DSheetPanelProps {
  doc: CadDocumentV1;
  activeSheet: CadSheetSpec;
  selectedIds: readonly string[];
  locks: readonly CadLockRecord[];
  bimPreview: Cad2DBimSyncPreviewResponse | null;
  bimPreviewLoading: boolean;
  bimCommitLoading: boolean;
  onToggleLayerProp: (layerId: string, prop: "frozen" | "locked") => void;
  onAcquireLock: (targetKind: "entity" | "layer" | "sheet", targetId: string) => void;
  onReleaseLock: (targetKind: "entity" | "layer" | "sheet", targetId: string) => void;
  onCalibrateUnderlay: (ptsSrc: [Point2D, Point2D], ptsDst: [Point2D, Point2D]) => void;
  onAttachXref: (sourceRefId: string) => void;
  onBindXref: (xrefId: string) => void;
  onUpdateSheetTitleBlock: (patch: Partial<CadSheetSpec>) => void;
  onPreviewBimSync: () => void;
  onCommitBimSync: () => void;
  onSolveConstraints: () => void;
  autoCollapse?: boolean;
}

type InspectorTab = "props" | "layers" | "xref" | "bim";

export default function Arch2DSheetPanel(props: Arch2DSheetPanelProps) {
  const [collapsed, setCollapsed] = useState(Boolean(props.autoCollapse));
  const userToggledRef = useRef(false);
  const [tab, setTab] = useState<InspectorTab>("bim");
  const [calSrc, setCalSrc] = useState("0,0;100,0");
  const [calDst, setCalDst] = useState("0,0;10,0");
  const [xrefRef, setXrefRef] = useState("sheet-grid-0");

  useEffect(() => {
    if (props.autoCollapse === undefined) return;
    if (userToggledRef.current) return;
    setCollapsed(props.autoCollapse);
  }, [props.autoCollapse]);

  const codeSummary = compute2DCodeSummary(props.doc);
  const selectedWall = (props.doc.walls ?? []).find((w) => props.selectedIds.includes(w.entity_id));
  const selectedEntity = props.doc.entities.find((e) => props.selectedIds.includes(e.entity_id));

  if (collapsed) {
    return (
      <div className="flex w-9 shrink-0 flex-col items-center border-l border-slate-200 bg-slate-50 py-2 dark:border-[#383C44] dark:bg-[#18191C]">
        <button
          type="button"
          aria-label="Expand 2D Inspector"
          onClick={() => {
            userToggledRef.current = true;
            setCollapsed(false);
          }}
          className="rounded-md p-1.5 text-slate-600 hover:bg-teal-50 hover:text-teal-800 dark:text-[#B8C0CC] dark:hover:bg-white/10 dark:hover:text-white"
        >
          <ChevronRight className="size-4 rotate-180" />
        </button>
      </div>
    );
  }

  const parsePair = (raw: string): [Point2D, Point2D] | null => {
    const parts = raw.split(";").map((s) => s.trim());
    if (parts.length !== 2) return null;
    const p0 = parts[0].split(",").map(Number);
    const p1 = parts[1].split(",").map(Number);
    if (p0.length !== 2 || p1.length !== 2 || [...p0, ...p1].some((n) => !Number.isFinite(n))) {
      return null;
    }
    return [
      [p0[0], p0[1]],
      [p1[0], p1[1]],
    ];
  };

  return (
    <aside
      data-testid="arch-2d-sheet-panel"
      aria-label="2D CAD Contextual Inspector"
      className="flex w-[280px] shrink-0 flex-col border-l border-slate-200 bg-white text-xs text-slate-800 dark:border-[#383C44] dark:bg-[#25272B] dark:text-[#F1F2F4]"
    >
      <div className="flex items-center justify-between border-b border-slate-200 bg-slate-50 px-2.5 py-1.5 dark:border-[#383C44] dark:bg-[#18191C]">
        <span className="font-semibold text-slate-800 dark:text-[#F1F2F4]">CAD Inspector</span>
        <button
          type="button"
          aria-label="Collapse 2D Inspector"
          onClick={() => {
            userToggledRef.current = true;
            setCollapsed(true);
          }}
          className="rounded p-1 text-slate-500 hover:bg-slate-200 dark:text-[#B8C0CC] dark:hover:bg-[#383C44]"
        >
          <ChevronRight className="size-3.5" />
        </button>
      </div>

      {/* Sub-tabs */}
      <div className="grid grid-cols-4 gap-1 border-b border-slate-200 bg-slate-50/70 p-1 text-[10.5px] dark:border-[#383C44] dark:bg-[#18191C]/70">
        {(
          [
            { id: "bim", label: "BIM Sync" },
            { id: "props", label: "Props" },
            { id: "layers", label: "Layers" },
            { id: "xref", label: "XREF/Cal" },
          ] as const
        ).map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => setTab(t.id)}
            className={cn(
              "rounded-md py-1 font-medium transition-colors",
              tab === t.id
                ? "bg-teal-700 text-white dark:bg-white dark:text-[#18191C]"
                : "text-slate-600 hover:bg-white hover:text-teal-800 dark:text-[#B8C0CC] dark:hover:bg-[#2E3137] dark:hover:text-white",
            )}
          >
            {t.label}
          </button>
        ))}
      </div>

      <div className="flex-1 space-y-3 overflow-y-auto p-2.5">
        {tab === "props" && (
          <>
            <section className="rounded-lg border border-slate-200 p-2 dark:border-[#383C44]">
              <div className="mb-1 font-semibold text-slate-700 dark:text-[#D1D5DB]">Selection & Annotative</div>
              {selectedWall ? (
                <div className="space-y-1 text-[11px] text-slate-600 dark:text-[#B8C0CC]">
                  <div>Wall: <span className="font-mono text-slate-900 dark:text-[#F1F2F4]">{selectedWall.entity_id}</span></div>
                  <div>Thickness: {(selectedWall.thickness_m * 1000).toFixed(0)} mm · Height: {(selectedWall.height_m ?? 3.2).toFixed(2)} m</div>
                  <div>Assembly: {selectedWall.assembly_id ?? "masonry_230"}</div>
                  <button
                    type="button"
                    onClick={() => props.onAcquireLock("entity", selectedWall.entity_id)}
                    className="mt-1 inline-flex items-center gap-1 rounded border border-slate-200 bg-slate-50 px-2 py-0.5 text-[10.5px] font-medium hover:bg-teal-50 dark:border-[#383C44] dark:bg-[#18191C] dark:hover:bg-white/10"
                  >
                    <Lock className="size-3" /> Acquire Lease
                  </button>
                </div>
              ) : selectedEntity ? (
                <div className="space-y-1 text-[11px] text-slate-600 dark:text-[#B8C0CC]">
                  <div>Entity: <span className="font-mono text-slate-900 dark:text-[#F1F2F4]">{selectedEntity.entity_id}</span></div>
                  <div>Kind: {selectedEntity.kind} · Layer: {selectedEntity.layer}</div>
                  <div>Annotative: {selectedEntity.annotative_scales?.join(", ") || props.activeSheet.scale_label}</div>
                </div>
              ) : (
                <p className="text-[11px] text-slate-500 dark:text-[#B8C0CC]">
                  Select a wall or entity to inspect properties, multi-layer composition, or locks.
                </p>
              )}
            </section>

            <section className="rounded-lg border border-slate-200 p-2 dark:border-[#383C44]">
              <div className="mb-1 flex items-center justify-between font-semibold text-slate-700 dark:text-[#D1D5DB]">
                <span>Constraints</span>
                <button
                  type="button"
                  onClick={props.onSolveConstraints}
                  className="rounded bg-teal-50 px-1.5 py-0.5 text-[10px] font-semibold text-teal-800 hover:bg-teal-100 dark:bg-white/12 dark:text-white dark:hover:bg-white/16"
                >
                  Solve
                </button>
              </div>
              <div className="text-[11px] text-slate-600 dark:text-[#B8C0CC]">
                Active constraints: {(props.doc.constraints ?? []).length}
              </div>
            </section>

            <section className="rounded-lg border border-slate-200 p-2 dark:border-[#383C44]">
              <div className="mb-1 font-semibold text-slate-700 dark:text-[#D1D5DB]">2D Code Checks</div>
              <ul className="space-y-1 text-[11px] text-slate-600 dark:text-[#B8C0CC]">
                <li>Walls: {codeSummary.wallCount} · Openings: {codeSummary.openingCount} · Rooms: {codeSummary.roomCount}</li>
                <li>ADA Turning Circles: {codeSummary.adaCircles.filter((a) => a.ok).length}/{codeSummary.adaCircles.length} OK</li>
                <li>Egress Paths: {codeSummary.egressPaths.length > 0 ? `${codeSummary.egressPaths[0].length_m.toFixed(1)} m` : "Add rooms + door"}</li>
              </ul>
            </section>
          </>
        )}

        {tab === "layers" && (
          <section className="space-y-1.5">
            <div className="flex items-center gap-1 font-semibold text-slate-700 dark:text-[#D1D5DB]">
              <Layers className="size-3.5 text-teal-700 dark:text-white" />
              <span>ISO 13567 Layers & Locks</span>
            </div>
            {props.doc.layers.map((ly) => {
              const lock = props.locks.find((l) => l.target_kind === "layer" && l.target_id === ly.id);
              return (
                <div
                  key={ly.id}
                  className="flex items-center justify-between gap-1 rounded-md border border-slate-100 bg-slate-50 px-2 py-1 text-[10.5px] dark:border-[#32363E] dark:bg-[#18191C]"
                >
                  <div className="flex min-w-0 items-center gap-1.5">
                    <span
                      className="size-2.5 shrink-0 rounded-xs"
                      style={{ backgroundColor: ly.color_hex ?? "#0f172a" }}
                    />
                    <span className="truncate font-mono font-medium text-slate-800 dark:text-[#F1F2F4]">{ly.id}</span>
                  </div>
                  <div className="flex shrink-0 items-center gap-1">
                    <button
                      type="button"
                      onClick={() => props.onToggleLayerProp(ly.id, "frozen")}
                      className={cn(
                        "rounded px-1 py-0.5 text-[9.5px]",
                        ly.frozen ? "bg-sky-100 text-sky-800 dark:bg-[#20394A] dark:text-[#7DD3FC]" : "bg-white text-slate-600 dark:bg-[#25272B] dark:text-[#B8C0CC]",
                      )}
                    >
                      {ly.frozen ? "Frozen" : "Vis"}
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        lock
                          ? props.onReleaseLock("layer", ly.id)
                          : props.onAcquireLock("layer", ly.id)
                      }
                      className={cn(
                        "rounded px-1 py-0.5 text-[9.5px]",
                        lock ? "bg-amber-100 text-amber-800 dark:bg-[#3F3017] dark:text-[#FCD581]" : "bg-white text-slate-600 dark:bg-[#25272B] dark:text-[#B8C0CC]",
                      )}
                    >
                      {lock ? "Unlock" : "Lock"}
                    </button>
                  </div>
                </div>
              );
            })}
          </section>
        )}

        {tab === "xref" && (
          <div className="space-y-3">
            <section className="rounded-lg border border-slate-200 p-2 dark:border-[#383C44]">
              <div className="mb-1.5 flex items-center gap-1 font-semibold text-slate-700 dark:text-[#D1D5DB]">
                <Crosshair className="size-3.5 text-teal-700 dark:text-white" />
                <span>Underlay 2-Pt Calibration</span>
              </div>
              <div className="space-y-1.5 text-[10.5px]">
                <label className="block">
                  <span className="text-slate-500 dark:text-[#B8C0CC]">Source pts (x1,y1;x2,y2)</span>
                  <input
                    type="text"
                    value={calSrc}
                    onChange={(e) => setCalSrc(e.target.value)}
                    className="mt-0.5 w-full rounded border border-slate-200 px-1.5 py-1 font-mono dark:border-[#383C44]"
                  />
                </label>
                <label className="block">
                  <span className="text-slate-500 dark:text-[#B8C0CC]">Target ENU (m)</span>
                  <input
                    type="text"
                    value={calDst}
                    onChange={(e) => setCalDst(e.target.value)}
                    className="mt-0.5 w-full rounded border border-slate-200 px-1.5 py-1 font-mono dark:border-[#383C44]"
                  />
                </label>
                <button
                  type="button"
                  onClick={() => {
                    const s = parsePair(calSrc);
                    const d = parsePair(calDst);
                    if (s && d) props.onCalibrateUnderlay(s, d);
                  }}
                  className="w-full rounded-md bg-teal-700 py-1 font-semibold text-white hover:bg-teal-800 dark:bg-white dark:text-[#18191C] dark:hover:bg-[#E5E7EB]"
                >
                  Apply 2-Point Calibration
                </button>
              </div>
            </section>

            <section className="rounded-lg border border-slate-200 p-2 dark:border-[#383C44]">
              <div className="mb-1.5 flex items-center gap-1 font-semibold text-slate-700 dark:text-[#D1D5DB]">
                <Link2 className="size-3.5 text-teal-700 dark:text-white" />
                <span>XREFs & Title Block</span>
              </div>
              <div className="flex gap-1">
                <input
                  type="text"
                  value={xrefRef}
                  onChange={(e) => setXrefRef(e.target.value)}
                  className="min-w-0 flex-1 rounded border border-slate-200 px-1.5 py-1 font-mono text-[10.5px] dark:border-[#383C44]"
                />
                <button
                  type="button"
                  onClick={() => props.onAttachXref(xrefRef)}
                  className="rounded bg-slate-800 px-2 py-1 text-[10.5px] font-medium text-white"
                >
                  Attach
                </button>
              </div>
              {(props.doc.xrefs ?? []).map((xr) => (
                <div key={xr.xref_id} className="mt-1.5 flex items-center justify-between rounded bg-slate-50 px-2 py-1 text-[10px] dark:bg-[#18191C]">
                  <span className="truncate font-mono">{xr.source_ref_id} ({xr.mode})</span>
                  {xr.mode !== "bind" && (
                    <button
                      type="button"
                      onClick={() => props.onBindXref(xr.xref_id)}
                      className="text-teal-700 underline dark:text-white"
                    >
                      Bind
                    </button>
                  )}
                </div>
              ))}
              <div className="mt-2 border-t border-slate-100 pt-2 dark:border-[#32363E]">
                <label className="block text-[10px] text-slate-500 dark:text-[#B8C0CC]">
                  Sheet Title (ISO 7200)
                  <input
                    type="text"
                    defaultValue={props.activeSheet.title}
                    onBlur={(e) => {
                      const nextTitle = e.target.value.trim();
                      if (nextTitle && nextTitle !== props.activeSheet.title) {
                        props.onUpdateSheetTitleBlock({ title: nextTitle });
                      }
                    }}
                    className="mt-0.5 w-full rounded border border-slate-200 px-1.5 py-1 text-[11px] dark:border-[#383C44]"
                  />
                </label>
              </div>
            </section>
          </div>
        )}

        {tab === "bim" && (
          <div className="space-y-2.5">
            <section className="rounded-lg border border-slate-200 bg-slate-50 p-2 dark:border-[#383C44] dark:bg-[#18191C]">
              <div className="flex items-center gap-1.5 font-semibold text-slate-800 dark:text-[#F1F2F4]">
                <ShieldCheck className="size-4 text-teal-700 dark:text-white" />
                <span>Bidirectional 2D ↔ 3D BIM Sync</span>
              </div>
              <p className="mt-1 text-[11px] text-slate-600 dark:text-[#B8C0CC]">
                Preview runs 6-Gate Pre-Save BIM QA, curved-wall sagitta check, and collaborative ownership guard before any 3D commit.
              </p>

              <button
                type="button"
                data-testid="arch-2d-bim-preview-btn"
                disabled={props.bimPreviewLoading}
                onClick={props.onPreviewBimSync}
                className="mt-2 w-full rounded-md border border-teal-700 bg-white py-1.5 text-[11px] font-semibold text-teal-800 hover:bg-teal-50 disabled:opacity-50 dark:border-white dark:bg-[#25272B] dark:text-white dark:hover:bg-white/10"
              >
                {props.bimPreviewLoading ? "Running BIM QA Preview…" : "Preview BIM Sync & QA"}
              </button>
            </section>

            {props.bimPreview && (
              <section
                data-testid="arch-2d-bim-preview-card"
                className="space-y-1.5 rounded-lg border border-slate-200 p-2 text-[11px] dark:border-[#383C44]"
              >
                <div className="flex items-center justify-between font-semibold">
                  <span>6-Gate BIM QA Preview</span>
                  {props.bimPreview.bim_qa_preview?.passed ? (
                    <span className="inline-flex items-center gap-1 text-emerald-700 dark:text-[#86EFAC]">
                      <CheckCircle2 className="size-3.5" /> PASS
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1 text-amber-700 dark:text-[#FCD581]">
                      <AlertTriangle className="size-3.5" /> CHECK
                    </span>
                  )}
                </div>

                <div className="text-slate-600 dark:text-[#B8C0CC]">
                  Walls: {props.bimPreview.wall_count} (Curved: {props.bimPreview.curved_wall_count}, Chords: {props.bimPreview.curved_tessellated_segments})
                </div>
                <div className="text-slate-600 dark:text-[#B8C0CC]">
                  Openings: {props.bimPreview.opening_count} · Rooms: {props.bimPreview.room_count}
                </div>

                {props.bimPreview.approved_part_warnings.length > 0 && (
                  <div className="rounded bg-amber-50 p-1.5 text-[10.5px] text-amber-900 dark:bg-[#332714] dark:text-[#FDE68A]">
                    {props.bimPreview.approved_part_warnings.join(" ")}
                  </div>
                )}

                <button
                  type="button"
                  data-testid="arch-2d-bim-commit-btn"
                  disabled={props.bimCommitLoading || !props.bimPreview.verification_2d.passed}
                  onClick={props.onCommitBimSync}
                  className="mt-1 inline-flex w-full items-center justify-center gap-1 rounded-md bg-teal-700 py-1.5 text-[11px] font-semibold text-white hover:bg-teal-800 disabled:opacity-40 dark:bg-white dark:text-[#18191C] dark:hover:bg-[#E5E7EB]"
                >
                  <span>{props.bimCommitLoading ? "Syncing 3D BIM…" : "Approve & Sync 3D"}</span>
                  <ArrowRight className="size-3.5" />
                </button>
              </section>
            )}
          </div>
        )}
      </div>
    </aside>
  );
}
