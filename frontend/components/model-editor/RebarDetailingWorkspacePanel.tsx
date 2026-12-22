"use client";

import React, { useMemo, useState } from "react";
import { api } from "@/lib/api";
import type { EditableModelComponent, EditableModelDocument } from "@/lib/types";
import type { EditableModelEditor } from "@/hooks/useEditableModelEditor";
import { clientAuditBbsAndClearance } from "@/lib/detailing-catalog";
import { AppendixACoverSectionSvg, BarShapeDiagramSvg } from "./rebar-shape-diagrams";
import { Button } from "@/components/ui/button";

export type CodeProfileId =
  | "IN_IS456_2000_IS13920_2016"
  | "US_ACI318_25_CRSI_31"
  | "UK_BS_EN1992_BS8666_2020"
  | "EU_EN1992_ISO3766_2003";

export const CODE_PROFILE_OPTIONS: Array<{ id: CodeProfileId; label: string }> = [
  { id: "IN_IS456_2000_IS13920_2016", label: "India (IS 456 / IS 13920 / IS 2502)" },
  { id: "US_ACI318_25_CRSI_31", label: "USA (ACI 318-25 / CRSI 31)" },
  { id: "UK_BS_EN1992_BS8666_2020", label: "UK (BS EN 1992 / BS 8666:2020)" },
  { id: "EU_EN1992_ISO3766_2003", label: "Europe (EN 1992 / EN 1998 / ISO 3766)" },
];

export interface ValidationFindingItem {
  finding_id: string;
  rule_id: string;
  rule_group: string;
  member_id: string;
  affected_bar_ids: string[];
  status: string;
  severity: string;
  measured_value_mm?: number | null;
  required_value_mm?: number | null;
  units?: string;
  source_clause?: string;
  evidence_summary?: string;
}

export interface ValidationReportState {
  release_status: string;
  blocking_reasons: string[];
  validation_summary: {
    passed: number;
    fail: number;
    not_checked: number;
    not_applicable: number;
    review_required: number;
    waived: number;
    blocker_or_critical_failures: number;
  };
  findings: ValidationFindingItem[];
  constructability: {
    narrowest_clear_passage_mm?: number | null;
    narrowest_passage_location?: string;
    aggregate_passage_ok?: boolean;
    vibrator_access_ok?: boolean;
    cage_total_weight_kg?: number;
    max_single_bar_length_m?: number;
    blocked_vibrator_zones?: string[];
    handling_segmentation_warnings?: string[];
  };
  disclaimer?: string;
}

interface HoldPointState {
  hold_point_id: string;
  stage: string;
  member_id: string;
  status: string;
  checklist: Record<string, boolean>;
}

function findFirstConcreteHost(
  components: EditableModelComponent[],
  selectedComp: EditableModelComponent | null | undefined,
) {
  if (selectedComp) {
    const m = (selectedComp.metadata as Record<string, unknown> | undefined)?.reinforcement_model as Record<string, unknown> | undefined;
    if (m) return { comp: selectedComp, rmodel: m };
  }
  for (const c of components) {
    const m = (c.metadata as Record<string, unknown> | undefined)?.reinforcement_model as Record<string, unknown> | undefined;
    if (m) return { comp: c, rmodel: m };
  }
  return null;
}

export function RebarDetailingWorkspacePanel({
  editor,
  codeProfileId,
  onCodeProfileChange,
  onStatusMessage,
}: {
  editor: EditableModelEditor;
  codeProfileId?: CodeProfileId;
  onCodeProfileChange?: (next: CodeProfileId) => void;
  onStatusMessage?: (msg: string) => void;
}) {
  const [localProfile, setLocalProfile] = useState<CodeProfileId>(codeProfileId ?? "IN_IS456_2000_IS13920_2016");
  const activeProfile = codeProfileId ?? localProfile;
  const setProfile = (val: CodeProfileId) => {
    setLocalProfile(val);
    onCodeProfileChange?.(val);
  };

  const [seismicZone, setSeismicZone] = useState<string>("III");
  const [exposureClass, setExposureClass] = useState<string>("moderate");
  const [maxAggMm, setMaxAggMm] = useState<number>(20);
  const [vibratorMm, setVibratorMm] = useState<number>(50);
  const [findingFilter, setFindingFilter] = useState<string>("all");
  const [auditReport, setAuditReport] = useState<ValidationReportState | null>(null);
  const [holdPoints, setHoldPoints] = useState<HoldPointState[]>([]);
  const [anchPreview, setAnchPreview] = useState<Record<string, unknown> | null>(null);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [bbsViewMode, setBbsViewMode] = useState<"schedule" | "validation" | "qc">("schedule");

  const components = useMemo(
    () => editor.document?.components ?? [],
    [editor.document?.components],
  );
  const liveBbs = useMemo(() => clientAuditBbsAndClearance(components), [components]);

  const selectedComp = editor.selected;
  const firstConcreteHost = useMemo(
    () => findFirstConcreteHost(components, selectedComp),
    [components, selectedComp],
  );

  const runHandbookValidation = async () => {
    if (!components.length || !editor.document) return;
    setBusyAction("validate");
    try {
      const res = await api.post<ValidationReportState>("/api/catalog/detailing/validate", {
        document: editor.document,
        code_profile_id: activeProfile,
        seismic_zone: seismicZone,
        exposure_class: exposureClass,
        max_aggregate_mm: maxAggMm,
        vibrator_needle_mm: vibratorMm,
      });
      setAuditReport(res);
      setBbsViewMode("validation");
      onStatusMessage?.(`Validation finished: Release Gate = ${res.release_status} (${res.validation_summary.passed} pass, ${res.validation_summary.fail} fail)`);
    } catch (err) {
      onStatusMessage?.(err instanceof Error ? err.message : "Could not run Handbook validation");
    } finally {
      setBusyAction(null);
    }
  };

  const runAnchorageCalculator = async () => {
    setBusyAction("anchorage");
    try {
      const res = await api.post<Record<string, unknown>>("/api/catalog/detailing/calc-anchorage-seismic", {
        code_profile_id: activeProfile,
        member_type: "column",
        concrete_grade: "M35",
        rebar_grade: activeProfile.startsWith("US_") ? "Gr60" : "Fe500D",
        bar_dia_mm: 20,
        tie_dia_mm: 10,
        width_mm: 450,
        depth_mm: 450,
        clear_span_or_height_mm: 3500,
        cover_mm: 40,
        seismic_zone: seismicZone,
      });
      setAnchPreview(res);
    } catch (err) {
      onStatusMessage?.(err instanceof Error ? err.message : "Could not compute anchorage & confinement");
    } finally {
      setBusyAction(null);
    }
  };

  const handleExplodeCage = async (memberComponentId: string) => {
    if (!editor.document) return;
    setBusyAction(`explode:${memberComponentId}`);
    try {
      const res = await api.post<{
        exploded_count: number;
        updated_document: EditableModelDocument;
        components: EditableModelComponent[];
      }>("/api/catalog/detailing/explode-member", {
        document: editor.document,
        member_component_id: memberComponentId,
      });
      if (res?.updated_document) {
        editor.commit?.(res.updated_document);
        onStatusMessage?.(`Exploded ${memberComponentId} into ${res.exploded_count} inspectable 3D bars.`);
      }
    } catch (err) {
      onStatusMessage?.(err instanceof Error ? err.message : "Could not explode rebar cage");
    } finally {
      setBusyAction(null);
    }
  };

  const handleEvaluateHoldPoints = async () => {
    if (!editor.document) return;
    setBusyAction("holdpoints");
    try {
      const res = await api.post<ValidationReportState>("/api/catalog/detailing/hold-point", {
        document: editor.document,
        code_profile_id: activeProfile,
      });
      setAuditReport(res);
      const findings = res.findings ?? [];
      const anyCoverSpacingFail = findings.some((f) => ["cover", "spacing", "fabrication"].includes(f.rule_group) && f.status === "FAIL");
      const anySeismicClashFail = findings.some((f) => ["seismic", "coordination", "constructability"].includes(f.rule_group) && f.status === "FAIL");
      const ready = res.release_status === "READY_FOR_ISSUE";
      const memberLabel = liveBbs.hybridMembers[0]?.memberId ?? "Project Cages";
      setHoldPoints([
        {
          hold_point_id: "HP-1",
          stage: "before_closing_formwork",
          member_id: memberLabel,
          status: anyCoverSpacingFail ? "HOLD_DEFECT" : "PASSED",
          checklist: { cover_ok: !anyCoverSpacingFail, spacing_ok: !anyCoverSpacingFail },
        },
        {
          hold_point_id: "HP-2",
          stage: "at_congested_joints",
          member_id: memberLabel,
          status: anySeismicClashFail ? "HOLD_DEFECT" : "PASSED",
          checklist: { joint_hoops_ok: !anySeismicClashFail, vibrator_ok: Boolean(res.constructability?.vibrator_access_ok) },
        },
        {
          hold_point_id: "HP-3",
          stage: "before_concrete_pour",
          member_id: memberLabel,
          status: ready ? "PASSED" : "PENDING",
          checklist: { design_verified: ready },
        },
        {
          hold_point_id: "HP-4",
          stage: "after_pour_records",
          member_id: memberLabel,
          status: "PENDING",
          checklist: { as_built_archived: false },
        },
      ]);
      setBbsViewMode("qc");
    } catch (err) {
      onStatusMessage?.(err instanceof Error ? err.message : "Could not evaluate pre-pour hold points");
    } finally {
      setBusyAction(null);
    }
  };

  const handleExportBbs = async (fmt: "csv" | "json") => {
    if (!components.length || !editor.document) return;
    setBusyAction(`export:${fmt}`);
    try {
      const res = await api.post<{
        bbs: Record<string, unknown>;
        csv: string;
        release_status: string;
      }>("/api/catalog/detailing/bbs-export", {
        document: editor.document,
        code_profile_id: activeProfile,
        seismic_zone: seismicZone,
        exposure_class: exposureClass,
        max_aggregate_mm: maxAggMm,
        vibrator_needle_mm: vibratorMm,
      });
      const isPreliminary = res.release_status !== "READY_FOR_ISSUE";
      const bodyStr =
        fmt === "csv"
          ? `${isPreliminary ? `# STATUS: ${res.release_status} — PRELIMINARY FOR ENGINEERING REVIEW ONLY\n` : ""}${res.csv}`
          : JSON.stringify({ release_status: res.release_status, preliminary: isPreliminary, bbs: res.bbs }, null, 2);
      const filename = `bbs_${activeProfile.toLowerCase()}.${fmt}`;
      const blob = new Blob([bodyStr], { type: fmt === "csv" ? "text/csv;charset=utf-8" : "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      a.click();
      URL.revokeObjectURL(url);
      onStatusMessage?.(
        isPreliminary
          ? `Downloaded preliminary BBS (${filename}) — Release Gate: ${res.release_status}`
          : `Exported approved BBS (${filename})`,
      );
    } catch (err) {
      onStatusMessage?.(err instanceof Error ? err.message : "BBS export failed");
    } finally {
      setBusyAction(null);
    }
  };

  const filteredFindings = useMemo(() => {
    const items = auditReport?.findings ?? [];
    if (findingFilter === "all") return items;
    if (findingFilter === "failures") return items.filter((f) => f.status === "FAIL" || f.status === "NOT_CHECKED");
    return items.filter((f) => f.rule_group === findingFilter);
  }, [auditReport, findingFilter]);

  const releaseBadgeStyle =
    auditReport?.release_status === "READY_FOR_ISSUE"
      ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-300"
      : auditReport?.release_status === "REVIEW_HOLD"
        ? "border-amber-500/40 bg-amber-500/15 text-amber-300"
        : "border-destructive/40 bg-destructive/15 text-destructive";

  const secDims = (firstConcreteHost?.rmodel?.section_dims_mm as Record<string, number> | undefined) ?? { width_mm: 350, depth_mm: 600 };
  const covSpec = (firstConcreteHost?.rmodel?.cover_by_face as Record<string, number> | undefined) ?? { left_mm: 40 };

  return (
    <div className="space-y-2.5 rounded border border-border/80 bg-black/20 p-2" aria-label="Live Bar Bending Schedule">
      {/* Header & Metrics Strip */}
      <div className="flex flex-wrap items-center justify-between gap-1 text-[11px] font-semibold">
        <span>Live Bar Bending Schedule (BBS)</span>
        <span className="tabular-nums text-primary">
          {liveBbs.totalRebarKg} kg · {liveBbs.totalBars} bars
        </span>
      </div>

      {liveBbs.ptCount > 0 && (
        <p className="text-[10px] text-muted-foreground">
          PT Tendons: {liveBbs.ptCount} ({liveBbs.ptWeightKg} kg) · Couplers: {liveBbs.couplerCount}
        </p>
      )}
      {liveBbs.conflicts.length > 0 && (
        <p role="alert" className="rounded bg-destructive/15 px-2 py-1 text-[10px] text-destructive">
          {liveBbs.conflicts.length} Host-Edit Override Conflict(s) detected
        </p>
      )}

      {/* Code Profile & Constructability Parameters */}
      <div className="grid grid-cols-2 gap-1.5 text-[10px]">
        <label className="col-span-2 space-y-0.5">
          <span className="text-muted-foreground">National Detailing Standard</span>
          <select
            aria-label="Detailing code profile"
            className="w-full rounded border border-border bg-background px-1.5 py-1 text-[11px]"
            value={activeProfile}
            onChange={(e) => setProfile(e.target.value as CodeProfileId)}
          >
            {CODE_PROFILE_OPTIONS.map((p) => (
              <option key={p.id} value={p.id}>
                {p.label}
              </option>
            ))}
          </select>
        </label>
        <label className="space-y-0.5">
          <span className="text-muted-foreground">Seismic Zone</span>
          <select
            aria-label="Seismic zone"
            className="w-full rounded border border-border bg-background px-1.5 py-1 text-[11px]"
            value={seismicZone}
            onChange={(e) => setSeismicZone(e.target.value)}
          >
            <option value="II">Zone II / SDC B</option>
            <option value="III">Zone III / SDC C</option>
            <option value="IV">Zone IV / SDC D</option>
            <option value="V">Zone V / SDC E-F</option>
            <option value="NONE">Non-Seismic</option>
          </select>
        </label>
        <label className="space-y-0.5">
          <span className="text-muted-foreground">Exposure Class</span>
          <select
            aria-label="Exposure class"
            className="w-full rounded border border-border bg-background px-1.5 py-1 text-[11px]"
            value={exposureClass}
            onChange={(e) => setExposureClass(e.target.value)}
          >
            <option value="mild">Mild (20-25 mm)</option>
            <option value="moderate">Moderate (30-40 mm)</option>
            <option value="severe">Severe / Marine (45-50 mm)</option>
            <option value="against_earth">Against Earth (75 mm)</option>
          </select>
        </label>
        <label className="space-y-0.5">
          <span className="text-muted-foreground">Max Agg (mm)</span>
          <input
            type="number"
            aria-label="Max aggregate size mm"
            min={10}
            max={50}
            value={maxAggMm}
            onChange={(e) => setMaxAggMm(Number(e.target.value) || 20)}
            className="w-full rounded border border-border bg-background px-1.5 py-0.5 text-[11px] tabular-nums"
          />
        </label>
        <label className="space-y-0.5">
          <span className="text-muted-foreground">Vibrator Ø (mm)</span>
          <input
            type="number"
            aria-label="Vibrator needle diameter mm"
            min={25}
            max={100}
            value={vibratorMm}
            onChange={(e) => setVibratorMm(Number(e.target.value) || 50)}
            className="w-full rounded border border-border bg-background px-1.5 py-0.5 text-[11px] tabular-nums"
          />
        </label>
      </div>

      {/* Action Buttons */}
      <div className="flex flex-wrap gap-1.5">
        <Button
          size="sm"
          variant="secondary"
          className="h-6 flex-1 text-[10px]"
          disabled={busyAction !== null || !components.length}
          onClick={runHandbookValidation}
        >
          {busyAction === "validate" ? "Validating..." : "Run Handbook Audit"}
        </Button>
        <Button
          size="sm"
          variant="outline"
          className="h-6 text-[10px]"
          disabled={busyAction !== null}
          onClick={runAnchorageCalculator}
        >
          Ld & Seismic Spec
        </Button>
        <Button
          size="sm"
          variant="outline"
          className="h-6 text-[10px]"
          disabled={busyAction !== null || !components.length}
          onClick={handleEvaluateHoldPoints}
        >
          Hold Points
        </Button>
      </div>

      {/* Release Gate Status */}
      {auditReport && (
        <div className={`rounded border px-2 py-1.5 text-[10px] ${releaseBadgeStyle}`} aria-label="Rebar release gate status">
          <div className="flex items-center justify-between font-semibold">
            <span>Release Gate: {auditReport.release_status}</span>
            <span className="tabular-nums">
              {auditReport.validation_summary.passed} Pass · {auditReport.validation_summary.fail} Fail · {auditReport.validation_summary.not_checked} Unchecked
            </span>
          </div>
          {auditReport.constructability?.narrowest_clear_passage_mm != null && (
            <p className="mt-0.5 text-[10px] opacity-90">
              Min Bar Passage: {auditReport.constructability.narrowest_clear_passage_mm} mm ·{" "}
              Vibrator Ø{vibratorMm}mm: {auditReport.constructability.vibrator_access_ok ? "OK" : "BLOCKED"}
            </p>
          )}
          {auditReport.blocking_reasons?.length > 0 && (
            <ul className="mt-1 list-disc pl-4 text-[10px]">
              {auditReport.blocking_reasons.slice(0, 3).map((r, i) => (
                <li key={i}>{r}</li>
              ))}
            </ul>
          )}
        </div>
      )}

      {/* Sub-view Switcher */}
      <div className="grid grid-cols-3 gap-1 text-[10px]">
        <button
          type="button"
          className={`rounded border px-1.5 py-1 ${bbsViewMode === "schedule" ? "border-primary bg-primary/15 text-primary font-medium" : "border-border/60 text-muted-foreground"}`}
          onClick={() => setBbsViewMode("schedule")}
        >
          BBS Schedule ({liveBbs.rows.length})
        </button>
        <button
          type="button"
          className={`rounded border px-1.5 py-1 ${bbsViewMode === "validation" ? "border-primary bg-primary/15 text-primary font-medium" : "border-border/60 text-muted-foreground"}`}
          onClick={() => setBbsViewMode("validation")}
        >
          Validation ({auditReport?.findings?.length ?? 0})
        </button>
        <button
          type="button"
          className={`rounded border px-1.5 py-1 ${bbsViewMode === "qc" ? "border-primary bg-primary/15 text-primary font-medium" : "border-border/60 text-muted-foreground"}`}
          onClick={() => setBbsViewMode("qc")}
        >
          Section & QC
        </button>
      </div>

      {/* View 1: Interactive BBS Schedule w/ SVG Shape Diagrams */}
      {bbsViewMode === "schedule" && (
        <div className="space-y-1.5">
          {liveBbs.rows.length === 0 ? (
            <p className="text-[10px] text-muted-foreground">
              Insert individual bars or generate a concrete member / full structure to populate the Bar Bending Schedule.
            </p>
          ) : (
            <div className="max-h-56 space-y-1.5 overflow-y-auto pr-0.5 text-[10px]">
              {liveBbs.rows.map((r, idx) => (
                <button
                  key={`${r.barMark}-${r.diaMm}-${idx}`}
                  type="button"
                  onClick={() => r.componentIds.length && editor.selectMany?.(r.componentIds)}
                  className="flex w-full items-center gap-2 rounded border border-border/60 bg-background/60 p-1.5 text-left hover:border-primary/60"
                  title="Click to select bars in 3D viewport"
                >
                  <BarShapeDiagramSvg
                    shapeCode={r.shapeCode}
                    scheduleDimsMm={r.scheduleDimsMm}
                    diameterMm={r.diaMm}
                    mandrelDiaMm={r.mandrelDiaMm}
                    hookAngleDeg={r.hookAngleDeg}
                    className="h-9 w-20 shrink-0"
                  />
                  <div className="min-w-0 flex-1 space-y-0.5">
                    <div className="flex items-center justify-between gap-1 font-medium">
                      <span className="truncate font-mono text-foreground">
                        {r.barMark} · Ø{r.diaMm} {r.steelGrade}
                      </span>
                      <span className="tabular-nums text-primary">{r.weightKg.toFixed(1)} kg</span>
                    </div>
                    <div className="flex items-center justify-between text-[9px] text-muted-foreground">
                      <span className="truncate">{r.group} · SC-{r.shapeCode}</span>
                      <span className="tabular-nums">
                        {r.count}× {r.cutLengthPerBarM.toFixed(2)}m (Mandrel Ø{Math.round(r.mandrelDiaMm)})
                      </span>
                    </div>
                  </div>
                </button>
              ))}
            </div>
          )}

          {/* Hybrid Member Cages (Full-Structure) -> Explode to Editable Bars */}
          {liveBbs.hybridMembers.length > 0 && (
            <div className="space-y-1 rounded border border-border/60 bg-black/30 p-1.5 text-[10px]">
              <p className="font-medium text-muted-foreground">
                Full-Structure Member Cages ({liveBbs.hybridMembers.length})
              </p>
              <div className="max-h-24 space-y-1 overflow-y-auto">
                {liveBbs.hybridMembers.slice(0, 8).map((hm) => (
                  <div key={hm.componentId} className="flex items-center justify-between gap-1">
                    <span className="truncate font-mono">{hm.memberId} ({hm.weightKg}kg)</span>
                    <Button
                      size="sm"
                      variant="ghost"
                      className="h-5 px-1.5 text-[9px] text-primary"
                      disabled={busyAction !== null}
                      onClick={() => handleExplodeCage(hm.componentId)}
                    >
                      Explode to 3D Bars
                    </Button>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Export Buttons */}
          {liveBbs.rows.length > 0 && (
            <div className="flex gap-1.5">
              <Button
                size="sm"
                variant="outline"
                className="h-6 flex-1 text-[10px]"
                disabled={busyAction !== null}
                onClick={() => handleExportBbs("csv")}
              >
                Export BBS CSV
              </Button>
              <Button
                size="sm"
                variant="outline"
                className="h-6 flex-1 text-[10px]"
                disabled={busyAction !== null}
                onClick={() => handleExportBbs("json")}
              >
                Export BBS JSON
              </Button>
            </div>
          )}
        </div>
      )}

      {/* View 2: Discrete Handbook Validation Findings */}
      {bbsViewMode === "validation" && (
        <div className="space-y-1.5 text-[10px]">
          <select
            aria-label="Filter validation findings"
            className="w-full rounded border border-border bg-background px-1.5 py-1 text-[10px]"
            value={findingFilter}
            onChange={(e) => setFindingFilter(e.target.value)}
          >
            <option value="all">All Rule Groups</option>
            <option value="failures">Failures &amp; Missing Design Inputs Only</option>
            <option value="input_integrity">Input Integrity &amp; Design Forces</option>
            <option value="cover">Concrete Cover (Outermost Steel Surface)</option>
            <option value="spacing">3D Clear Bar Spacing</option>
            <option value="seismic">Seismic Confinement &amp; 135° Hooks</option>
            <option value="fabrication">Mandrel &amp; Bending Manufacturability</option>
            <option value="splices">Development Ld &amp; Splice Zones</option>
            <option value="constructability">Vibrator, Aggregate &amp; Handling</option>
            <option value="coordination">PT Ducts &amp; Opening Coordination</option>
            <option value="tolerances">Fabrication &amp; Placement Tolerances</option>
          </select>
          <div className="max-h-48 space-y-1 overflow-y-auto">
            {filteredFindings.length === 0 ? (
              <p className="text-muted-foreground">Click &quot;Run Handbook Audit&quot; to inspect rule-by-rule findings.</p>
            ) : (
              filteredFindings.map((f) => (
                <button
                  key={f.finding_id}
                  type="button"
                  onClick={() => {
                    const targets = f.affected_bar_ids.length ? f.affected_bar_ids : [f.member_id];
                    editor.selectMany?.(targets);
                  }}
                  className="w-full rounded border border-border/60 bg-background/50 p-1.5 text-left hover:border-primary/60"
                >
                  <div className="flex items-center justify-between font-medium">
                    <span className="truncate font-mono">{f.rule_id}</span>
                    <span
                      className={
                        f.status === "PASS"
                          ? "text-emerald-400"
                          : f.status === "FAIL"
                            ? "text-destructive"
                            : "text-amber-400"
                      }
                    >
                      {f.status}
                    </span>
                  </div>
                  <p className="mt-0.5 text-[9px] text-muted-foreground">{f.evidence_summary}</p>
                </button>
              ))
            )}
          </div>
        </div>
      )}

      {/* View 3: Appendix A Cross-Section + Anchorage Calc + Pre-Pour Hold Points */}
      {bbsViewMode === "qc" && (
        <div className="space-y-2 text-[10px]">
          <AppendixACoverSectionSvg
            widthMm={secDims.width_mm ?? 350}
            depthMm={secDims.depth_mm ?? 600}
            coverMm={covSpec.left_mm ?? 40}
          />
          {anchPreview && (
            <div className="rounded border border-border/60 bg-background/60 p-1.5 space-y-0.5">
              <p className="font-semibold text-primary">
                Anchorage &amp; Seismic Summary ({String((anchPreview.tension as Record<string, unknown>)?.code_profile_id ?? activeProfile)})
              </p>
              <p>
                Tension Ld = {String((anchPreview.tension as Record<string, unknown>)?.development_length_ld_mm ?? "-")} mm ·
                Lap = {String((anchPreview.tension as Record<string, unknown>)?.lap_length_mm ?? "-")} mm
              </p>
              <p>
                Comp Ld = {String((anchPreview.compression as Record<string, unknown>)?.development_length_ld_mm ?? "-")} mm ·
                lo = {String((anchPreview.seismic_confinement as Record<string, unknown>)?.confinement_zone_length_mm ?? "-")} mm ·
                so max = {String((anchPreview.seismic_confinement as Record<string, unknown>)?.confinement_spacing_max_mm ?? "-")} mm
              </p>
            </div>
          )}
          {holdPoints.length > 0 && (
            <div className="max-h-32 space-y-1 overflow-y-auto">
              {holdPoints.slice(0, 6).map((hp) => (
                <div key={hp.hold_point_id} className="flex items-center justify-between rounded border border-border/60 px-2 py-1">
                  <span className="truncate">{hp.member_id} · {hp.stage.replaceAll("_", " ")}</span>
                  <span className={hp.status === "PASSED" ? "text-emerald-400 font-medium" : "text-amber-400 font-medium"}>
                    {hp.status}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
