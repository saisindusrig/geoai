"use client";

import { useMemo, useState } from "react";
import { useParams } from "next/navigation";
import { Circle, Clock, Download } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ProjectError, ProjectLoading } from "@/components/layout/ProjectHeader";
import MetricCard from "@/components/project-results/MetricCard";
import ProjectResultShell from "@/components/project-results/ProjectResultShell";
import ReadinessAndOwnerBanner from "@/components/project-results/ReadinessAndOwnerBanner";
import ResultPageHeader from "@/components/project-results/ResultPageHeader";
import { StatusPill } from "@/components/project-results/StatusPill";
import ScenarioSelector from "@/components/scenarios/ScenarioSelector";
import EmptyState from "@/components/ui/empty-state";
import { GlassCard } from "@/components/ui/glass-card";
import { useProjectData } from "@/hooks/useProjectData";
import { toast } from "@/lib/toast";
import { useUserPreferences } from "@/lib/user-preferences";
import { cn } from "@/lib/utils";

export default function TimelinePage() {
  const params = useParams<{ id: string }>();
  const projectId = Number(params.id);
  const {
    project,
    scenarios,
    scenarioSummaries,
    scenario,
    selectScenario,
    design,
    calc,
    summaryStats,
    loading,
    error,
    load,
  } = useProjectData(projectId);
  const { preferences } = useUserPreferences();
  const [selecting, setSelecting] = useState(false);

  const sequence = useMemo(
    () => design?.construction_sequence ?? [],
    [design?.construction_sequence],
  );
  const permissions = Array.isArray(design?.required_permissions) ? design.required_permissions : null;
  const timeline = calc?.timeline;
  const months = timeline?.estimated_months_medium as number | undefined;
  const timelineNote = typeof timeline?.note === "string" ? timeline.note : null;

  const ganttPhases = useMemo(() => {
    if (sequence.length === 0) return [];
    const totalMonths = months && months > 0 ? months : sequence.length;
    const perPhase = totalMonths / sequence.length;
    return sequence.map((step, i) => {
      const durationMonths = Math.round(perPhase * 10) / 10;
      const startPct = Math.round((i / sequence.length) * 1000) / 10;
      const widthPct = Math.max(8, Math.round((1 / sequence.length) * 1000) / 10);
      return { step, durationMonths, startPct, widthPct };
    });
  }, [months, sequence]);

  if (loading) return <ProjectLoading />;
  if (error || !project) return <ProjectError error={error || "Not found"} onRetry={load} />;

  const revisionId = design?.editable_model_revision_id ?? null;
  const revisionNumber = design?.editable_model_revision_number ?? null;

  const downloadTimeline = () => {
    if (!design) return;
    const payload = {
      project: project.name,
      scenario_id: scenario?.id ?? null,
      revision_id: revisionId,
      disclaimer: "Preliminary planning only — not for construction approval",
      timeline,
      construction_sequence: sequence,
      required_permissions: design.required_permissions,
    };
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${project.name.replace(/\s+/g, "-").toLowerCase()}-timeline.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <ProjectResultShell projectId={projectId} stats={summaryStats} maxWidth="max-w-5xl">
      <ResultPageHeader
        title="Construction Timeline"
        subtitle="Preliminary construction sequence and duration estimate."
        status={design ? undefined : "Pending design"}
        actions={
          design ? (
            <Button variant="secondary" size="sm" className="gap-2" onClick={downloadTimeline}>
              <Download className="h-3.5 w-3.5" />
              Download Timeline
            </Button>
          ) : undefined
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

      <div className="max-w-xs">
        <ScenarioSelector
          projectId={projectId}
          scenarios={scenarios}
          selectedId={scenario?.id ?? null}
          disabled={selecting}
          onSelect={(s) => {
            const summary = scenarioSummaries.find((x) => x.scenario_id === s.id);
            if (!summary) return;
            setSelecting(true);
            void selectScenario(summary)
              .catch((reason) => {
                toast(
                  reason instanceof Error ? reason.message : "Scenario could not be opened.",
                  { variant: "error" },
                );
              })
              .finally(() => setSelecting(false));
          }}
        />
      </div>

      {!design && (
        <GlassCard className="p-8">
          <EmptyState
            icon={Clock}
            title="No timeline yet"
            description="Generate a design to see the construction sequence and duration estimates."
          />
        </GlassCard>
      )}

      {design && (
        <>
          <div className="grid sm:grid-cols-3 gap-3">
            <MetricCard label="Duration (low)" value={timeline?.estimated_months_low != null ? `${timeline.estimated_months_low}` : "—"} unit="months" />
            <MetricCard label="Duration (medium)" value={months != null ? `${months}` : "—"} unit="months — planning default" highlight />
            <MetricCard label="Duration (high)" value={timeline?.estimated_months_high != null ? `${timeline.estimated_months_high}` : "—"} unit="months" />
          </div>

          <GlassCard className="p-4 sm:p-6">
            <div className="flex items-center gap-2 mb-6">
              <h3 className="text-sm font-semibold text-foreground">Construction sequence</h3>
              <StatusPill label="Preliminary" variant="warning" />
            </div>

            <div className="grid gap-6 lg:grid-cols-[1fr_280px]">
              <div className="space-y-0">
                {sequence.length === 0 && <p className="text-sm text-muted-foreground">Construction sequence has not been supplied.</p>}
                {ganttPhases.map((phase, i) => (
                  <div key={i} className="flex gap-4">
                    <div className="flex flex-col items-center">
                      <div
                        className={cn(
                          "flex h-9 w-9 items-center justify-center rounded-full border",
                          i === 0
                            ? "border-primary/40 bg-primary/10 text-primary"
                            : "border-border bg-background-secondary text-muted-foreground",
                        )}
                      >
                        <Circle className="h-4 w-4" />
                      </div>
                      {i < sequence.length - 1 && (
                        <div className="w-px flex-1 bg-border min-h-[20px]" />
                      )}
                    </div>
                    <div className="pb-5 pt-0.5 flex-1">
                      <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Phase {i + 1}</p>
                      <p className="text-sm font-medium text-foreground mt-0.5">{phase.step}</p>
                      {months != null && (
                        <p className="text-[11px] text-muted-foreground mt-0.5 font-data">~{phase.durationMonths} months</p>
                      )}
                    </div>
                  </div>
                ))}
              </div>

              {ganttPhases.length > 0 && (
                <div className="hidden lg:block rounded-lg border border-border bg-background-secondary/80 p-4">
                  <p className="text-[10px] font-semibold uppercase tracking-wide text-muted-foreground mb-3">Gantt preview</p>
                  <div className="space-y-2" data-testid="timeline-gantt-bars">
                    {ganttPhases.map((phase, i) => (
                      <div key={i} className="flex items-center gap-2">
                        <span className="text-[9px] text-muted-foreground w-4 shrink-0">{i + 1}</span>
                        <div className="relative flex-1 h-5 rounded bg-muted overflow-hidden">
                          <div
                            data-testid={`gantt-bar-${i}`}
                            className="h-full rounded bg-primary/80"
                            style={{
                              marginLeft: `${phase.startPct}%`,
                              width: `${Math.min(phase.widthPct, 100 - phase.startPct)}%`,
                            }}
                            title={`${phase.step} (~${phase.durationMonths} mo)`}
                          />
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </GlassCard>

          {permissions === null && <p role="status" className="text-sm text-warning-text">Required permissions and surveys have not been supplied. Professional review is required.</p>}
          {permissions !== null && permissions.length > 0 && (
            <GlassCard className="p-4 sm:p-5">
              <h3 className="text-sm font-semibold text-foreground mb-3">Required permissions & surveys</h3>
              <ul className="space-y-2">
                {permissions.map((p, i) => (
                  <li key={i} className="flex items-start gap-2 text-sm text-muted-foreground">
                    <Circle aria-hidden="true" className="h-4 w-4 shrink-0 text-primary mt-0.5" />
                    {p}
                  </li>
                ))}
              </ul>
            </GlassCard>
          )}

          <p className="text-[11px] leading-relaxed text-muted-foreground border-l-2 border-warning pl-3">
            {timelineNote ??
              "Timeline excludes approval delays, monsoon impact, land acquisition, and utility shifting unless explicitly modeled."}
          </p>
        </>
      )}
    </ProjectResultShell>
  );
}
