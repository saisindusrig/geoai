"use client";

import { useParams } from "next/navigation";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  ArrowUpRight,
  Box,
  Calculator,
  Calendar,
  FileJson,
  FileSpreadsheet,
  FileText,
  Layers,
  Mountain,
  Plus,
  Trash2,
} from "lucide-react";
import { ProjectError, ProjectLoading } from "@/components/layout/ProjectHeader";
import RevisionReportExport from "@/components/project-results/RevisionReportExport";
import ExportCard from "@/components/project-results/ExportCard";
import ProjectResultShell from "@/components/project-results/ProjectResultShell";
import ReadinessAndOwnerBanner from "@/components/project-results/ReadinessAndOwnerBanner";
import ResultPageHeader from "@/components/project-results/ResultPageHeader";
import RiskList from "@/components/project-results/RiskList";
import EmptyState from "@/components/ui/empty-state";
import { GlassCard } from "@/components/ui/glass-card";
import { Input } from "@/components/ui/input";
import ProjectValidationPanel from "@/components/project/ProjectValidationPanel";
import { useWorkspaceDevice } from "@/hooks/useWorkspaceDevice";
import { useUnsavedChanges } from "@/hooks/useUnsavedChanges";
import { useProjectData } from "@/hooks/useProjectData";
import { api, apiUrl } from "@/lib/api";
import type { SurveyStatus } from "@/lib/types";
import { formatEngineeringQty, fxDisclosureText, normalizeCurrency } from "@/lib/engineering-format";
import { useUserPreferences } from "@/lib/user-preferences";
import { formatCurrency } from "@/lib/utils";
import { toast } from "@/lib/toast";

const EXPORTS = [
  { id: "csv", label: "Excel BOQ", desc: "Bill of quantities spreadsheet (CSV)", icon: FileSpreadsheet, preview: "Line items, rates, quantities", fileType: "CSV" },
  { id: "json", label: "Project Data", desc: "Complete structured JSON export", icon: FileJson, preview: "Parameters, geometry, estimates", fileType: "JSON" },
  { id: "geojson", label: "Site GeoJSON", desc: "Boundary, alignment & site layers", icon: FileJson, preview: "GIS-compatible site data", fileType: "GeoJSON" },
] as const;

export default function ReportPage() {
  const params = useParams<{ id: string }>();
  const projectId = Number(params.id);
  const desktopEditing = useWorkspaceDevice() === "desktop";
  const { project, design, summaryStats, loading, error, load, modelFile, calc, estimate, scenario, scenarioSummaries, selectScenario } =
    useProjectData(projectId);
  const { preferences } = useUserPreferences();
  const serverAssumptions = scenario?.assumptions_json ?? [];
  const [editing, setEditing] = useState(false);
  const savingRef = useRef(false);
  const [saving, setSaving] = useState(false);
  const [draftAssumptions, setDraftAssumptions] = useState<string[]>([]);
  useUnsavedChanges(editing && JSON.stringify(draftAssumptions) !== JSON.stringify(serverAssumptions));
  const [surveyResource, setSurveyResource] = useState<{projectId:number;value:SurveyStatus|null}|null>(null);
  const surveyStatus=surveyResource?.projectId===projectId?surveyResource.value:null;
  const requestEpoch = useRef(0);
  const invalidateRequests=useCallback(()=>{requestEpoch.current++;},[]);
  useEffect(()=>{
    invalidateRequests();
    savingRef.current=false;
    let active=true;
    queueMicrotask(()=>{if(active){setEditing(false);setDraftAssumptions([]);setSaving(false);}});
    return()=>{active=false;invalidateRequests();};
  },[projectId,scenario?.id,invalidateRequests]);
  const assumptions = editing && desktopEditing ? draftAssumptions : serverAssumptions;

  useEffect(() => {
    let cancelled=false;
    api
      .getOptional<SurveyStatus>(`/api/projects/${projectId}/survey/status`)
      .then(value=>{if(!cancelled)setSurveyResource({projectId,value});})
      .catch(() => {if(!cancelled)setSurveyResource({projectId,value:null});});
    return()=>{cancelled=true;};
  }, [projectId]);

  const saveAssumptions = async () => {
    if (!scenario || savingRef.current) return;
    savingRef.current = true;
    const epoch=requestEpoch.current;
    setSaving(true);
    try {
      await api.put(`/api/projects/${projectId}/scenarios/${scenario.id}/assumptions`, {
        assumptions: draftAssumptions,
      });
      if(epoch!==requestEpoch.current)return;
      setEditing(false);
      toast("Assumptions saved", { variant: "success" });
      try { await load(); } catch { if(epoch===requestEpoch.current)toast("Assumptions saved; report refresh failed. Reload to review the saved notes.", { variant:"error" }); }
    } catch (reason) {
      if(epoch===requestEpoch.current)toast(reason instanceof Error ? reason.message : "Assumptions could not be saved. Retry with your draft retained.", { variant: "error" });
    } finally {
      if(epoch===requestEpoch.current){savingRef.current = false;setSaving(false);}
    }
  };

  if (loading) return <ProjectLoading />;
  if (error || !project) return <ProjectError error={error || "Not found"} onRetry={load} />;

  const cost = estimate?.cost_summary ?? calc?.cost_summary;
  const sourceCurrency = normalizeCurrency(cost?.currency || "INR");
  const displayCurrency = preferences.currency;
  const fxNote = fxDisclosureText(sourceCurrency, displayCurrency);
  const timeline = calc?.timeline;
  const revisionId = design?.editable_model_revision_id ?? scenario?.design_output_json?.editable_model_revision_id ?? null;
  const revisionNumber = design?.editable_model_revision_number ?? scenario?.design_output_json?.editable_model_revision_number ?? null;
  const revQuery = revisionId != null ? `?revision_id=${revisionId}` : scenario?.id != null ? `?scenario_id=${scenario.id}` : "";

  return (
    <ProjectResultShell projectId={projectId} stats={summaryStats} maxWidth="max-w-none px-4 sm:px-6 lg:px-8">
      <ResultPageHeader
        title="Reports & Export Center"
        subtitle="Export engineering reports, BOQ spreadsheets, and 3D/BIM files."
        actions={
          <>
            {!!scenarioSummaries?.length && (
              <select
                aria-label="Report source scenario"
                className="h-9 rounded-lg border border-border bg-card px-3 py-1.5 leading-normal text-xs font-medium text-foreground focus:border-primary focus:outline-none"
                value={scenario?.id ?? ""}
                onChange={(event) => {
                  const selected = scenarioSummaries.find((s) => s.scenario_id === Number(event.target.value));
                  if (selected) {
                    void selectScenario(selected).catch(() =>
                      toast("Scenario could not be opened. Current report source retained.", { variant: "error" }),
                    );
                  }
                }}
              >
                <option value="" disabled>Select scenario</option>
                {scenarioSummaries.map((s) => (
                  <option key={s.scenario_id} value={s.scenario_id}>
                    {s.name} (ID {s.scenario_id})
                  </option>
                ))}
              </select>
            )}
            <Link
              href={`/projects/${projectId}/estimate`}
              className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-border bg-card px-3 text-xs font-medium text-foreground transition-colors hover:bg-surface-hover"
            >
              <Calculator className="size-3.5 text-primary" />
              <span>BOQ &amp; Estimate</span>
            </Link>
            <Link
              href={`/projects/${projectId}/workspace`}
              className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-primary px-3 text-xs font-medium text-primary-foreground transition-colors hover:bg-primary/90"
            >
              <span>3D Workspace</span>
              <ArrowUpRight className="size-3.5" />
            </Link>
          </>
        }
      />

      <ReadinessAndOwnerBanner
        scenarioId={scenario?.id ?? null}
        scenarioName={scenario?.name ?? null}
        revisionId={revisionId}
        revisionNumber={revisionNumber}
        codeStandard={preferences.codeStandard}
        assumedInputs={scenario?.assumptions_json ?? design?.assumptions ?? null}
        requiredEngineerReview={design?.required_engineer_review}
      />

      <RevisionReportExport key={`${projectId}:${scenario?.id}`} projectId={projectId} scenarioId={scenario?.id ?? null} />

      <section aria-label="Export downloads" className="space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold text-foreground">Deliverables &amp; Model Files</h2>
          <span className="text-xs text-muted-foreground">8 exports</span>
        </div>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {EXPORTS.map(({ id, label, desc, icon, fileType }) => (
          <ExportCard
            key={id}
            title={label}
            description={desc}
            fileType={fileType}
            icon={icon}
            href={apiUrl(`/api/projects/${projectId}/exports/${id}`)}
            available={!!design || id === "json" || id === "geojson"}
            unavailableReason={!design ? "Generate a design in AI Design Studio first." : undefined}
          />
        ))}

        {surveyStatus?.survey_mode_enabled && (
          <>
            <ExportCard
              title="Survey terrain GLB"
              description="Engineering terrain mesh from survey DEM"
              fileType="GLB"
              icon={Mountain}
              href={apiUrl(`/api/projects/${projectId}/exports/terrain.glb`)}
              available={surveyStatus.postgis_available}
              unavailableReason="Requires PostGIS and survey-grade DEM."
            />
            <ExportCard
              title="Survey roads GLB"
              description="Engineering centerline mesh export"
              fileType="GLB"
              icon={Layers}
              href={apiUrl(`/api/projects/${projectId}/exports/roads.glb`)}
              available={surveyStatus.postgis_available}
              unavailableReason="Requires PostGIS and imported vectors."
            />
            <ExportCard
              title="Accuracy report"
              description="Latest survey validation JSON"
              fileType="JSON"
              icon={FileJson}
              href={apiUrl(`/api/projects/${projectId}/exports/accuracy-report.json`)}
              available={surveyStatus.postgis_available}
              unavailableReason="Run survey validation first."
            />
          </>
        )}

        <ExportCard
          title="3D Model"
          description={modelFile ? "Conceptual GLB for BIM review" : "Generate a design first"}
          fileType="GLB"
          icon={Box}
          href={modelFile ? apiUrl(`/api/projects/${projectId}/exports/model.glb${revQuery}`) : undefined}
          available={!!modelFile}
          unavailableReason="Generate a design to export the 3D model."
        />

        <ExportCard
          title="BIM Model"
          description={modelFile ? "5-tier georeferenced IFC4 STEP model" : "Generate a design first"}
          fileType="IFC4"
          icon={Layers}
          href={modelFile ? apiUrl(`/api/projects/${projectId}/exports/model.ifc${revQuery}`) : undefined}
          available={!!modelFile}
          unavailableReason="Generate a design to export the IFC4 BIM model."
        />

        <ExportCard
          title="AutoCAD DXF"
          description={modelFile ? "3D layered DXF for AutoCAD & Civil 3D" : "Generate a design first"}
          fileType="DXF"
          icon={Box}
          href={modelFile ? apiUrl(`/api/projects/${projectId}/exports/model.dxf${revQuery}`) : undefined}
          available={!!modelFile}
          unavailableReason="Generate a design to export the 3D DXF."
        />

        <ExportCard
          title="2D Profile"
          description={modelFile ? "Elevation profile SVG with spans & grades" : "Generate a design first"}
          fileType="SVG"
          icon={FileText}
          href={modelFile ? apiUrl(`/api/projects/${projectId}/exports/profile.svg${revQuery}`) : undefined}
          available={!!modelFile}
          unavailableReason="Generate a design to export the 2D profile."
        />

        <ExportCard
          title="Timeline"
          description="View sequence and export from Timeline page"
          fileType="PAGE"
          icon={Calendar}
          hrefPage={`/projects/${projectId}/timeline`}
          actionLabel="Open Timeline"
          available={!!design}
          unavailableReason="Generate a design to view timeline."
        />
        </div>
      </section>

      {design ? (
        <GlassCard className="p-4 sm:p-6 space-y-5">
          <h3 className="text-sm font-semibold text-foreground">Report preview</h3>

          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <PreviewSection title="Executive summary" body={design.summary} />
            <PreviewSection
              title="Quantity snapshot"
              body={
                estimate
                  ? `Concrete ${formatEngineeringQty(estimate.concrete_m3, "m³", preferences.units)} · Steel & Rebar ${formatEngineeringQty((estimate.steel_kg ?? 0) + (estimate.rebar_kg ?? 0), "kg", preferences.units)} · Cement ${estimate.cement_bags.toLocaleString(preferences.units === "imperial" ? "en-US" : "en-IN")} bags`
                  : "BOQ available after estimate generation."
              }
            />
            <PreviewSection
              title="Cost summary"
              body={
                cost
                  ? `Medium ${formatCurrency(cost.total_medium, displayCurrency, { convertFrom: sourceCurrency })} (${formatCurrency(cost.total_low, displayCurrency, { convertFrom: sourceCurrency })} – ${formatCurrency(cost.total_high, displayCurrency, { convertFrom: sourceCurrency })})${fxNote ? ` · ${fxNote}` : ""}`
                  : "Cost summary pending."
              }
            />
            <PreviewSection
              title="Timeline summary"
              body={
                timeline
                  ? `~${timeline.estimated_months_medium} months (${timeline.estimated_months_low}–${timeline.estimated_months_high})`
                  : "Timeline pending."
              }
            />
          </div>

          <div className="grid gap-5 lg:grid-cols-12">
            <section className="lg:col-span-7">
              <div className="flex items-center justify-between mb-2">
                <h4 className="text-sm font-semibold text-foreground">Assumptions</h4>
              {scenario && desktopEditing && (
                <div className="flex items-center gap-3">
                  {editing && (
                    <button
                      type="button"
                      disabled={saving}
                      onClick={() => {
                        setDraftAssumptions([...serverAssumptions]);
                        setEditing(false);
                      }}
                      className="text-xs text-muted-foreground hover:text-foreground"
                    >
                      Cancel
                    </button>
                  )}
                  <button
                    type="button"
                    disabled={saving}
                    aria-busy={saving}
                    onClick={() => {
                      if (editing) {
                        void saveAssumptions();
                      } else {
                        setDraftAssumptions([...serverAssumptions]);
                        setEditing(true);
                      }
                    }}
                    className="text-xs font-medium text-primary hover:underline"
                  >
                    {saving ? "Saving…" : editing ? "Save" : "Edit"}
                  </button>
                </div>
              )}
            </div>
            {editing && desktopEditing ? (
              <div className="space-y-1.5">
                {assumptions.map((a, i) => (
                  <div key={i} className="flex items-center gap-1.5">
                    <Input
                      aria-label={`Assumption ${i + 1}`}
                      value={a}
                      disabled={saving}
                      onChange={(e) =>
                        setDraftAssumptions((prev) => prev.map((x, j) => (j === i ? e.target.value : x)))
                      }
                      className="h-8 flex-1 text-xs bg-background-secondary/80 border-border"
                    />
                    <button
                      type="button"
                      disabled={saving}
                      aria-label={`Remove assumption ${i + 1}`}
                      onClick={() => setDraftAssumptions((prev) => prev.filter((_, j) => j !== i))}
                      className="grid size-8 shrink-0 place-items-center rounded-lg border border-border text-muted-foreground hover:bg-destructive/10 hover:text-destructive"
                    >
                      <Trash2 className="size-3.5" />
                    </button>
                  </div>
                ))}
                <button
                  type="button"
                  disabled={saving}
                  onClick={() => setDraftAssumptions((prev) => [...prev, ""])}
                  className="inline-flex h-8 items-center gap-1 rounded-lg border border-dashed border-border px-2.5 text-xs font-medium text-muted-foreground hover:border-primary/40 hover:text-primary"
                >
                  <Plus className="size-3.5" />
                  Add assumption
                </button>
              </div>
            ) : (
              <ul className="text-xs text-muted-foreground list-disc pl-4 space-y-0.5">
                {assumptions.map((a, i) => (
                  <li key={i}>{a}</li>
                ))}
              </ul>
            )}
            </section>

            <section className="lg:col-span-5">
              <h4 className="text-sm font-semibold text-foreground mb-2">Risk checklist</h4>
              <RiskList items={design.risks} />
            </section>
          </div>
        </GlassCard>
      ) : (
        <GlassCard className="p-8">
          <EmptyState
            title="No completed design yet"
            description="Generate one in AI Design Studio to unlock full report preview and exports."
          />
        </GlassCard>
      )}

      <section
        aria-label="Export scope"
        className="rounded-xl border border-border bg-card/60 px-4 py-2.5 text-xs text-muted-foreground"
      >
        <p className="text-[11px] leading-relaxed">
          Deliverables below use the latest saved project planning state; the PDF control below explicitly selects a scenario and revision, and does not certify calculations or engineering approvals.
        </p>
      </section>

      <details className="rounded-xl border border-border bg-card/60 px-4 py-3 text-xs text-muted-foreground">
        <summary className="cursor-pointer font-medium text-foreground">
          Project readiness checks
        </summary>
        <div className="mt-3 space-y-3">
          <ProjectValidationPanel projectId={projectId} readOnly={!desktopEditing} />
        </div>
      </details>
    </ProjectResultShell>
  );
}

function PreviewSection({ title, body }: { title: string; body: string }) {
  return (
    <div className="rounded-lg border border-border bg-background/60 p-3">
      <p className="text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">{title}</p>
      <p className="mt-1.5 text-xs leading-relaxed text-foreground-secondary line-clamp-4">{body}</p>
    </div>
  );
}
