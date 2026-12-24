"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ArrowLeft, GitCompare, Pin } from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ProjectError, ProjectLoading } from "@/components/layout/ProjectHeader";
import ChartCard from "@/components/project-results/ChartCard";
import ProjectResultShell from "@/components/project-results/ProjectResultShell";
import ReadinessAndOwnerBanner from "@/components/project-results/ReadinessAndOwnerBanner";
import ResultPageHeader from "@/components/project-results/ResultPageHeader";
import { StatusPill } from "@/components/project-results/StatusPill";
import EmptyState from "@/components/ui/empty-state";
import { GlassCard } from "@/components/ui/glass-card";
import { Button } from "@/components/ui/button";
import ScenarioComparePanel from "@/components/workspace/ScenarioComparePanel";
import { useProjectData } from "@/hooks/useProjectData";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format-display";
import { scenarioChartData } from "@/lib/scenario-chart-data";
import { CHART } from "@/lib/chart-theme";
import { formatEngineeringQty } from "@/lib/engineering-format";
import { useUserPreferences } from "@/lib/user-preferences";
import { formatCurrency } from "@/lib/utils";
import type { ScenarioCompareResult, ScenarioSummary } from "@/lib/types";
import { cn } from "@/lib/utils";

type Filter = "all" | "latest" | "completed";

const pinStorageKey = (projectId: number) => `project-${projectId}-pinned-scenario`;

export default function ScenarioComparePage() {
  const params = useParams<{ id: string }>();
  const projectId = Number(params.id);
  return <ScenarioCompareContent key={params.id} projectId={projectId} />;
}

function ScenarioCompareContent({ projectId }: { projectId: number }) {
  const router = useRouter();
  const { project, scenario, scenarioSummaries, loading, error, load, summaryStats, selectScenario } =
    useProjectData(projectId);
  const { preferences } = useUserPreferences();
  const [filter, setFilter] = useState<Filter>("all");
  const [selectedCompare, setSelectedCompare] = useState<number[]>([]);
  const [compareResult, setCompareResult] = useState<ScenarioCompareResult | null>(null);
  const comparingRef = useRef(false);
  const [compareError, setCompareError] = useState("");
  const [comparing, setComparing] = useState(false);
  const [pinVersion, setPinVersion] = useState(0);
  const [openingId, setOpeningId] = useState<number | null>(null);
  const opening = useRef(false);
  const active = useRef(true);
  const compareEpoch = useRef(0);
  const invalidateComparison = useCallback(()=>{compareEpoch.current++;},[]);
  useEffect(() => { active.current = true; return () => { active.current = false; invalidateComparison(); }; }, [invalidateComparison]);

  const pinnedId = useMemo(() => {
    if (typeof window === "undefined") return null;
    const raw = localStorage.getItem(pinStorageKey(projectId));
    return raw ? Number(raw) : null;
    // eslint-disable-next-line react-hooks/exhaustive-deps -- pinVersion bumps after pin toggle
  }, [projectId, pinVersion]);

  const filtered = useMemo(() => {
    let list = [...scenarioSummaries];
    if (filter === "completed") list = list.filter((s) => s.status === "completed");
    if (filter === "latest")
      list = list.sort((a, b) => +new Date(b.created_at ?? 0) - +new Date(a.created_at ?? 0)).slice(0, 3);
    return list;
  }, [scenarioSummaries, filter]);

  const completed = useMemo(
    () => scenarioSummaries.filter((s) => s.status === "completed"),
    [scenarioSummaries],
  );

  const chartData = useMemo(() => scenarioChartData(completed, compareResult), [completed, compareResult]);

  const bestCost = useMemo(() => {
    if (chartData.length === 0) return null;
    const costs = chartData.map((d) => d.cost).filter((c): c is number => c !== null && c >= 0);
    return costs.length ? Math.min(...costs) : null;
  }, [chartData]);

  const toggleCompare = (id: number) => {
    compareEpoch.current++;
    setCompareResult(null);
    setSelectedCompare((prev) => {
      if (prev.includes(id)) return prev.filter((x) => x !== id);
      if (prev.length >= 4) return prev;
      return [...prev, id];
    });
  };

  const togglePin = (id: number) => {
    const key = pinStorageKey(projectId);
    if (pinnedId === id) localStorage.removeItem(key);
    else localStorage.setItem(key, String(id));
    setPinVersion((v) => v + 1);
  };

  const runCompare = useCallback(async () => {
    if (selectedCompare.length < 2 || comparingRef.current) return;
    comparingRef.current = true;
    setCompareError("");
    setComparing(true);
    const epoch = ++compareEpoch.current;
    try {
      const result = await api.post<ScenarioCompareResult>(
        `/api/projects/${projectId}/scenarios/compare`,
        { scenario_ids: selectedCompare },
      );
      if (active.current && epoch === compareEpoch.current) setCompareResult(result);
    } catch (error) {
      if (active.current && epoch === compareEpoch.current) setCompareError(error instanceof Error ? error.message : "Comparison could not be loaded. Please retry.");
    } finally {
      comparingRef.current = false;
      if (active.current) setComparing(false);
    }
  }, [projectId, selectedCompare]);

  const openScenario = async (summary: ScenarioSummary) => {
    if (opening.current) return;
    opening.current = true;
    setOpeningId(summary.scenario_id);
    setCompareError("");
    try {
      const selected = await selectScenario(summary);
      if (selected && active.current) router.push(`/projects/${projectId}/workspace`);
    } catch (reason) {
      if (active.current) setCompareError(reason instanceof Error ? reason.message : "Scenario could not be opened. Your current selection is retained.");
    } finally {
      opening.current = false;
      if (active.current) setOpeningId(null);
    }
  };

  if (loading) return <ProjectLoading message="Loading scenarios…" />;
  if (error || !project) return <ProjectError error={error || "Not found"} onRetry={load} />;

  return (
    <ProjectResultShell projectId={projectId} stats={summaryStats} maxWidth="max-w-[1400px]">
      {compareError && <p role="alert" className="text-sm text-destructive">{compareError} Your selected scenarios are retained; retry Compare.</p>}
      <ResultPageHeader
        title="Scenario Comparison"
        subtitle="Compare cost, validation, geometry modes, and warnings across design runs."
        status={completed.length >= 2 ? "Ready to compare" : "Need more scenarios"}
        statusVariant={completed.length >= 2 ? "success" : "warning"}
        actions={
          <div className="flex flex-wrap gap-2">
            {selectedCompare.length >= 2 && (
              <Button size="sm" className="gap-1.5" disabled={comparing} onClick={runCompare}>
                <GitCompare className="h-3.5 w-3.5" />
                Compare {selectedCompare.length}
              </Button>
            )}
            <Link href={`/projects/${projectId}/workspace`}>
              <Button variant="secondary" size="sm" className="gap-1.5">
                <ArrowLeft className="h-3.5 w-3.5" />
                Back to Studio
              </Button>
            </Link>
          </div>
        }
      />

      <ReadinessAndOwnerBanner
        scenarioId={scenario?.id ?? null}
        scenarioName={scenario?.name ?? null}
        revisionId={scenario?.design_output_json?.editable_model_revision_id ?? null}
        revisionNumber={scenario?.design_output_json?.editable_model_revision_number ?? null}
        codeStandard={preferences.codeStandard}
        assumedInputs={scenario?.assumptions_json ?? scenario?.design_output_json?.assumptions ?? null}
        requiredEngineerReview={scenario?.design_output_json?.required_engineer_review}
      />

      <div className="flex flex-wrap gap-2">
        {(
          [
            { id: "completed" as const, label: "Completed" },
            { id: "latest" as const, label: "Latest" },
            { id: "all" as const, label: "All" },
          ] as const
        ).map(({ id, label }) => (
          <button
            key={id}
            type="button"
            onClick={() => setFilter(id)}
            className={cn(
              "rounded-lg border px-3 py-1.5 text-[11px] font-medium transition-all",
              filter === id
                ? "border-ring bg-[var(--surface-active-tool,var(--surface-active))] text-primary"
                : "border-border text-muted-foreground hover:text-foreground",
            )}
          >
            {label}
          </button>
        ))}
      </div>

      {completed.length < 2 ? (
        <GlassCard className="p-10">
          <EmptyState
            icon={GitCompare}
            title="Scenario comparison needs two saved alternatives"
            description="Open the workspace to create a scenario and save a model. Scenario metadata and model revisions do not establish structural adequacy or verified quantities."
          />
          <div className="mt-6 flex justify-center">
            <Link href={`/projects/${projectId}/workspace`}>
              <Button size="sm">Open workspace</Button>
            </Link>
          </div>
        </GlassCard>
      ) : (
        <>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            {[
              { title: "Cost (medium)", key: "cost" as const, format: (v: number) => formatCurrency(v, preferences.currency) },
              { title: preferences.units === "imperial" ? "Concrete (yd³)" : "Concrete (m³)", key: "cement" as const, format: (v: number) => formatEngineeringQty(v, "m³", preferences.units) },
              { title: preferences.units === "imperial" ? "Steel (lb)" : "Steel (tonnes)", key: "steel" as const, format: (v: number) => preferences.units === "imperial" ? formatEngineeringQty(v * 1000, "kg", "imperial") : `${v.toFixed(1)} t` },
              { title: "Duration (mo)", key: "duration" as const, format: (v: number) => v.toFixed(1) },
            ].map(({ title, key, format }) => (
              <ChartCard key={key} title={title} subtitle={`${chartData.filter(row => row[key] !== null).length}/${chartData.length} scenarios have recorded values. Missing values are omitted; recorded zero is retained.`} height="h-44 sm:h-48">
                {chartData.some(row => row[key] !== null) ? (
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={chartData}>
                    <CartesianGrid strokeDasharray="3 3" stroke={CHART.grid} vertical={false} />
                    <XAxis dataKey="name" tick={{ fontSize: 9, fill: CHART.tick }} axisLine={false} tickLine={false} />
                    <YAxis tick={{ fontSize: 9, fill: CHART.tick }} axisLine={false} tickLine={false} />
                    <Tooltip formatter={(v) => v == null ? "Not available" : format(Number(v))} contentStyle={CHART.tooltip} />
                    <Bar dataKey={key} fill={CHART.accent} radius={[4, 4, 0, 0]} maxBarSize={36} />
                  </BarChart>
                </ResponsiveContainer>
                ) : <p className="text-sm text-muted-foreground">No recorded values available for this metric.</p>}
              </ChartCard>
            ))}
          </div>

          <GlassCard className="overflow-hidden">
            <div className="overflow-x-auto">
              <table className="data-table w-full min-w-[720px]">
                <thead>
                  <tr>
                    <th className="sticky left-0 z-10 bg-background-secondary min-w-[140px]">Metric</th>
                    {completed.map((s) => (
                      <th key={s.scenario_id} className="min-w-[160px]">
                        <span className="block truncate">{s.name}</span>
                        <StatusPill label={s.status} variant={s.status === "completed" ? "success" : "warning"} className="mt-1" />
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {[
                    {
                      label: "Cost",
                      get: (s: ScenarioSummary) => s.cost_total,
                      format: (v: number | null | undefined, s?: ScenarioSummary) =>
                        v != null ? formatCurrency(v, preferences.currency, { convertFrom: s?.cost_currency }) : "—",
                      best: "min" as const,
                    },
                    {
                      label: "Validation score",
                      get: (s: ScenarioSummary) => s.validation_score,
                      format: (v: number | null | undefined) => (v != null ? String(v) : "—"),
                      best: "max" as const,
                    },
                    {
                      label: "Validation status",
                      get: (s: ScenarioSummary) => s.validation_status,
                      format: (v: string | null | undefined) => v ?? "—",
                    },
                    {
                      label: "Length (m)",
                      get: (s: ScenarioSummary) => s.length_m,
                      format: (v: number | null | undefined) => (v != null ? String(v) : "—"),
                    },
                    {
                      label: "Lanes / width",
                      get: (s: ScenarioSummary) =>
                        [s.lanes != null ? `${s.lanes} ln` : null, s.width_m != null ? `${s.width_m}m` : null]
                          .filter(Boolean)
                          .join(" · ") || null,
                      format: (v: string | null) => v ?? "—",
                    },
                    {
                      label: "Max grade %",
                      get: (s: ScenarioSummary) => s.max_grade_percent,
                      format: (v: number | null | undefined) => (v != null ? v.toFixed(1) : "—"),
                    },
                    {
                      label: "Geometry / elevation",
                      get: (s: ScenarioSummary) => `${s.geometry_mode ?? "—"} / ${s.elevation_mode ?? "—"}`,
                      format: (v: string) => v,
                    },
                    {
                      label: "Warnings",
                      get: (s: ScenarioSummary) => s.warning_count,
                      format: (v: number | undefined) => v == null ? "—" : String(v),
                      best: "min" as const,
                    },
                  ].map((row) => {
                    const values = completed.map((s) => row.get(s));
                    const numeric = values.filter((v): v is number => typeof v === "number");
                    const bestVal =
                      "best" in row && row.best === "min" && numeric.length
                        ? Math.min(...numeric)
                        : "best" in row && row.best === "max" && numeric.length
                          ? Math.max(...numeric)
                          : null;
                    return (
                      <tr key={row.label}>
                        <td className="sticky left-0 z-10 bg-background-secondary text-xs font-medium text-muted-foreground">
                          {row.label}
                        </td>
                        {completed.map((s, i) => {
                          const raw = values[i];
                          const display = (row.format as (v: never, item?: ScenarioSummary) => string)(raw as never, s);
                          const isBest = typeof raw === "number" && bestVal != null && raw === bestVal;
                          return (
                            <td
                              key={s.scenario_id}
                              className={cn("text-xs font-data", isBest && "text-success font-semibold")}
                            >
                              {display}
                            </td>
                          );
                        })}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </GlassCard>
        </>
      )}

      {filtered.length > 0 && (
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {filtered.map((s) => {
            const isBest = s.cost_total != null && bestCost != null && s.cost_total === bestCost;
            const checked = selectedCompare.includes(s.scenario_id);
            const isPinned = pinnedId === s.scenario_id;
            return (
              <GlassCard
                key={s.scenario_id}
                className={cn(
                  "p-4",
                  isBest && "border-success/40",
                  isPinned && "border-ring",
                )}
              >
                <div className="flex items-start justify-between gap-2 mb-2">
                  <div className="flex items-start gap-2 min-w-0">
                    <input
                      type="checkbox"
                      aria-label={`Compare ${s.name}`}
                      disabled={s.status !== "completed"}
                      checked={checked}
                      onChange={() => toggleCompare(s.scenario_id)}
                      className="mt-1 shrink-0"
                    title={s.status === "completed" ? "Include in compare" : "Save a completed scenario before comparing"}
                    />
                    <h3 className="text-sm font-semibold text-foreground truncate">{s.name}</h3>
                  </div>
                  <StatusPill label={s.status} variant={s.status === "completed" ? "success" : "warning"} />
                </div>
                <p className="text-[11px] text-muted-foreground mb-3">{formatDateTime(s.created_at ?? "")}</p>
                <dl className="grid grid-cols-2 gap-2 text-[11px] mb-3">
                  <div>
                    <dt className="text-muted-foreground">Cost</dt>
                    <dd className="font-data font-medium text-foreground">
                      {s.cost_total != null ? formatCurrency(s.cost_total, preferences.currency, { convertFrom: s.cost_currency }) : "—"}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-muted-foreground">Validation</dt>
                    <dd className="font-data font-medium text-foreground">
                      {s.validation_status ?? "—"}
                      {s.validation_score != null ? ` (${s.validation_score})` : ""}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-muted-foreground">Steel</dt>
                    <dd className="font-data text-foreground-secondary">
                      {s.materials_summary?.steel_kg != null
                        ? formatEngineeringQty(s.materials_summary.steel_kg, "kg", preferences.units)
                        : "—"}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-muted-foreground">Warnings</dt>
                    <dd className="font-data text-foreground-secondary">{s.warning_count ?? "—"}</dd>
                  </div>
                </dl>
                <p className="text-[11px] text-muted-foreground line-clamp-2 mb-3">
                  {s.generation_mode ?? "—"} · {s.geometry_mode ?? "—"} / {s.elevation_mode ?? "—"}
                </p>
                <div className="flex gap-2">
                  <Button
                    size="sm"
                    variant="secondary"
                    className="flex-1 h-8 text-[11px]"
                    disabled={openingId !== null}
                    onClick={() => void openScenario(s)}
                  >
                    {openingId === s.scenario_id ? "Opening…" : "View in studio"}
                  </Button>
                  <Button
                    size="sm"
                    variant="ghost"
                    className={cn("h-8 px-2", isPinned && "text-primary")}
                    title={isPinned ? "Unpin scenario" : "Pin scenario"}
                    onClick={() => togglePin(s.scenario_id)}
                  >
                    <Pin className="h-3.5 w-3.5" />
                  </Button>
                </div>
              </GlassCard>
            );
          })}
        </div>
      )}

      {compareResult && (
        <ScenarioComparePanel
          result={compareResult}
          summaries={scenarioSummaries}
          onClose={() => setCompareResult(null)}
        />
      )}
    </ProjectResultShell>
  );
}
