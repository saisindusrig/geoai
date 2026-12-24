"use client";

import { useParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Download, TrendingUp } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ProjectError, ProjectLoading } from "@/components/layout/ProjectHeader";
import ChartCard from "@/components/project-results/ChartCard";
import MetricCard from "@/components/project-results/MetricCard";
import ProjectResultShell from "@/components/project-results/ProjectResultShell";
import ReadinessAndOwnerBanner from "@/components/project-results/ReadinessAndOwnerBanner";
import ResultPageHeader from "@/components/project-results/ResultPageHeader";
import ScenarioSelector from "@/components/scenarios/ScenarioSelector";
import { StatusPill } from "@/components/project-results/StatusPill";
import EmptyState from "@/components/ui/empty-state";
import { GlassCard } from "@/components/ui/glass-card";
import { DownloadButton } from "@/components/ui/download-button";
import { Tabs } from "@/components/ui/tabs";
import { TableScrollRegion } from "@/components/ui/table-scroll-region";
import { useProjectData } from "@/hooks/useProjectData";
import { api } from "@/lib/api";
import { pctDiff } from "@/lib/format-display";
import { CHART } from "@/lib/chart-theme";
import { formatEngineeringQty, formatMoney, fxDisclosureText, normalizeCurrency } from "@/lib/engineering-format";
import { useUserPreferences } from "@/lib/user-preferences";
import { formatCurrency } from "@/lib/utils";
import type { QuantityEstimate } from "@/lib/types";

const PHASES = ["all", "foundation", "structure", "road", "pipeline", "finishing"] as const;
const CAT_COLORS = CHART.colors;

export default function CostDashboardPage() {
  const params = useParams<{ id: string }>();
  const projectId = Number(params.id);
  const { project, scenarios, scenarioSummaries, scenario, selectScenario, calc, summaryStats, loading, error, load } =
    useProjectData(projectId);
  const { preferences } = useUserPreferences();
  const [phase, setPhase] = useState<(typeof PHASES)[number]>("all");
  const [retryVersion, setRetryVersion] = useState(0);
  const [resource, setResource] = useState<{key:string;value:QuantityEstimate|null;error:string}|null>(null);

  const scenarioId = scenario?.id;
  const resourceKey = `${projectId}:${scenarioId ?? "none"}:${retryVersion}`;

  useEffect(() => {
    let cancelled = false;
    if (!scenarioId) return;
    api
      .getOptional<QuantityEstimate>(`/api/projects/${projectId}/estimates?scenario_id=${scenarioId}`)
      .then((e) => {
        if (cancelled) return;
        if (e && e.design_scenario_id !== scenarioId) throw new Error("Estimate scenario does not match the selected design. No cost data displayed.");
        setResource({key:resourceKey,value:e,error:""});
      })
      .catch((reason) => {
        if (!cancelled) setResource({key:resourceKey,value:null,error:reason instanceof Error ? reason.message : "Cost data could not be loaded."});
      });
    return () => {
      cancelled = true;
    };
  }, [projectId, scenarioId, resourceKey]);

  const currentResource = resource?.key === resourceKey ? resource : null;
  const estimateLoading = !!scenarioId && currentResource === null;
  const estimateError = currentResource?.error ?? "";
  const activeEstimate = currentResource?.value ?? null;
  const activeCalc = scenario?.design_output_json?.calculated ?? calc;

  const filteredItems = useMemo(() => {
    if (!activeEstimate) return [];
    if (phase === "all") return activeEstimate.line_items;
    return activeEstimate.line_items.filter(
      (i) => i.category.toLowerCase().includes(phase) || i.item_name.toLowerCase().includes(phase),
    );
  }, [activeEstimate, phase]);

  const categoryData = useMemo(() => {
    const map = new Map<string, number>();
    for (const item of filteredItems) {
      if (item.rate == null || !Number.isFinite(item.rate)) continue;
      const amt = item.amount != null && Number.isFinite(item.amount) ? item.amount : item.quantity * item.rate;
      map.set(item.category, (map.get(item.category) ?? 0) + amt);
    }
    return Array.from(map.entries()).map(([name, value]) => ({ name, value }));
  }, [filteredItems]);

  const costBreakdown = useMemo(() => {
    if (!activeCalc?.cost_summary) return [];
    const c = activeCalc.cost_summary;
    return [
      { name: "Direct", value: c.direct_cost },
      { name: "Contingency", value: c.contingency },
      { name: "Design/Survey", value: c.design_survey_approval },
    ].filter((x) => x.value > 0);
  }, [activeCalc]);

  const largestDriver = useMemo(() => {
    if (categoryData.length === 0) return null;
    const top = [...categoryData].sort((a, b) => b.value - a.value)[0];
    return top;
  }, [categoryData]);

  const lineSubtotal = useMemo(
    () => filteredItems.reduce((s, i) => {
      if (i.rate == null || !Number.isFinite(i.rate)) return s;
      const amt = i.amount != null && Number.isFinite(i.amount) ? i.amount : i.quantity * i.rate;
      return s + amt;
    }, 0),
    [filteredItems],
  );

  if (loading) return <ProjectLoading />;
  if (error || !project) return <ProjectError error={error || "Not found"} onRetry={load} />;

  const cost = activeEstimate?.cost_summary ?? activeCalc?.cost_summary;
  const missingRateItems = (activeEstimate?.line_items ?? []).filter(
    (item) => item.rate == null || item.amount == null || item.pricing_status === "unknown",
  );
  const unpricedCount = Math.max(cost?.unpriced_item_count ?? 0, missingRateItems.length);
  const isPartialTotal = cost?.total_status === "PARTIAL_EXCLUSIONS" || unpricedCount > 0;
  const sourceCurrency = normalizeCurrency(cost?.currency || activeEstimate?.line_items?.[0]?.currency || "INR");
  const displayCurrency = preferences.currency;
  const fxNote = fxDisclosureText(sourceCurrency, displayCurrency);
  const moneyFmt = (val: number) => formatCurrency(val, displayCurrency, { convertFrom: sourceCurrency });
  const axisFmt = (val: number) => formatMoney(val, displayCurrency, { compact: true, convertFrom: sourceCurrency });

  const revisionId = scenario?.design_output_json?.editable_model_revision_id ?? null;
  const revisionNumber = scenario?.design_output_json?.editable_model_revision_number ?? null;

  return (
    <ProjectResultShell projectId={projectId} stats={summaryStats}>
      <ResultPageHeader
        title="Cost Analysis"
        subtitle="Compare low, medium, and high preliminary cost estimates by category."
        status={activeEstimate ? undefined : "Pending design"}
        actions={
          activeEstimate ? (
            <DownloadButton path={`/api/projects/${projectId}/exports/csv?scenario_id=${scenarioId}${revisionId != null ? `&revision_id=${revisionId}` : ""}`} filename={`boq_project_${projectId}_scenario_${scenarioId}.csv`} size="sm" variant="secondary" className="gap-1.5"><Download className="h-3.5 w-3.5" />Export CSV</DownloadButton>
          ) : undefined
        }
      />

      <ReadinessAndOwnerBanner
        scenarioId={scenario?.id ?? null}
        scenarioName={scenario?.name ?? null}
        revisionId={revisionId}
        revisionNumber={revisionNumber}
        codeStandard={preferences.codeStandard}
        assumedInputs={scenario?.assumptions_json ?? scenario?.design_output_json?.assumptions ?? null}
        requiredEngineerReview={scenario?.design_output_json?.required_engineer_review}
      />

      <div className="max-w-xs">
        <ScenarioSelector
          projectId={projectId}
          scenarios={scenarios}
          selectedId={scenario?.id ?? null}
          onSelect={(s) => {
            const summary = scenarioSummaries.find((x) => x.scenario_id === s.id);
            if (summary) void selectScenario(summary).catch(reason=>setResource({key:resourceKey,value:null,error:reason instanceof Error ? reason.message : "Scenario could not be selected."}));
          }}
        />
      </div>

      {estimateLoading && <p role="status" className="text-sm text-muted-foreground">Loading costs for the selected scenario…</p>}
      {estimateError && <div role="alert" className="rounded border border-destructive/30 p-4 text-sm"><p>{estimateError} No previous scenario costs are shown.</p><Button variant="secondary" size="sm" className="mt-2" onClick={()=>setRetryVersion(value=>value+1)}>Retry cost data</Button></div>}
      {!estimateLoading && !estimateError && !activeEstimate && (
        <GlassCard className="p-8">
          <EmptyState
            title="No cost data yet"
            description="This scenario has no recorded planning estimate. A saved model or conceptual proposal alone does not establish verified quantities or costs."
          />
        </GlassCard>
      )}

      {activeEstimate && (
        <>
          <div className="overflow-x-auto scrollbar-none -mx-1 px-1">
            <Tabs
              tabs={PHASES.map((p) => ({
                id: p,
                label: p === "all" ? "All Phases" : p.charAt(0).toUpperCase() + p.slice(1),
              }))}
              active={phase}
              onChange={(id) => setPhase(id as typeof phase)}
              className="min-w-max"
            />
          </div>

          {cost && (
            <div className="space-y-2">
              <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                <MetricCard
                  label="Low estimate"
                  value={moneyFmt(cost.total_low)}
                  unit={pctDiff(cost.total_low, cost.total_medium) ? `${pctDiff(cost.total_low, cost.total_medium)} vs medium` : undefined}
                />
                <MetricCard
                  label={isPartialTotal ? "Partial planning total" : "Medium estimate"}
                  value={moneyFmt(cost.total_medium)}
                  unit={`Default planning estimate · ${cost.contingency_percent ?? preferences.contingencyPct}% cont.`}
                  highlight
                />
                <MetricCard
                  label="High estimate"
                  value={moneyFmt(cost.total_high)}
                  unit={pctDiff(cost.total_medium, cost.total_high) ? `${pctDiff(cost.total_medium, cost.total_high)} vs medium` : undefined}
                />
              </div>
              {isPartialTotal && (
                <p role="status" className="text-xs text-warning-text">
                  Partial planning total: {unpricedCount} {unpricedCount === 1 ? "item has" : "items have"} an unknown (rate missing) value and {unpricedCount === 1 ? "is" : "are"} excluded from totals.
                </p>
              )}
              {fxNote && <p className="text-[11px] text-muted-foreground">{fxNote}</p>}
            </div>
          )}

          {largestDriver && (
            <GlassCard className="flex items-center gap-3 px-4 py-3">
              <TrendingUp className="h-4 w-4 text-accent shrink-0" />
              <p className="text-sm text-muted-foreground">
                Largest cost driver:{" "}
                <span className="font-medium text-foreground">{largestDriver.name}</span>
                <span className="font-data text-primary ml-2">
                  {moneyFmt(largestDriver.value)}
                </span>
              </p>
            </GlassCard>
          )}

          <div className="grid gap-6 lg:grid-cols-2 lg:items-stretch">
            <ChartCard title="Cost by category" subtitle={`Amount in ${displayCurrency}`}>
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={categoryData} margin={{ top: 4, right: 8, left: 0, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke={CHART.grid} vertical={false} />
                  <XAxis dataKey="name" tick={{ fontSize: 9, fill: CHART.tick }} axisLine={false} tickLine={false} />
                  <YAxis
                    tick={{ fontSize: 9, fill: CHART.tick }}
                    axisLine={false}
                    tickLine={false}
                    tickFormatter={(v) => axisFmt(Number(v))}
                  />
                  <Tooltip contentStyle={CHART.tooltip} formatter={(v) => moneyFmt(Number(v))} />
                  <Bar dataKey="value" fill={CHART.primary} radius={[6, 6, 0, 0]} maxBarSize={40} />
                </BarChart>
              </ResponsiveContainer>
            </ChartCard>

            <ChartCard title="Cost composition" subtitle="Direct, contingency & approvals">
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={costBreakdown}
                    dataKey="value"
                    nameKey="name"
                    cx="50%"
                    cy="45%"
                    innerRadius={48}
                    outerRadius={72}
                    paddingAngle={2}
                  >
                    {costBreakdown.map((_, i) => (
                      <Cell key={i} fill={CAT_COLORS[i % CAT_COLORS.length]} />
                    ))}
                  </Pie>
                  <Tooltip contentStyle={CHART.tooltip} formatter={(v) => moneyFmt(Number(v))} />
                  <Legend
                    wrapperStyle={{ fontSize: 11, color: CHART.tick }}
                    formatter={(value, entry) => {
                      const val = (entry.payload as { value: number })?.value;
                      const total = costBreakdown.reduce((s, x) => s + x.value, 0);
                      const pct = total ? Math.round((val / total) * 100) : 0;
                      return `${value} (${pct}%)`;
                    }}
                  />
                </PieChart>
              </ResponsiveContainer>
            </ChartCard>
          </div>

          <GlassCard className="overflow-hidden">
            <div className="border-b border-border px-4 py-3 flex items-center gap-2">
              <h3 className="text-sm font-semibold text-foreground">Line items</h3>
              <StatusPill label="Preliminary" variant="warning" />
            </div>
            <TableScrollRegion label="Cost line items">
              <table className="data-table w-full min-w-[640px]">
                <thead>
                  <tr>
                    {["Item", "Category", "Qty", "Rate", "Amount"].map((h, i) => (
                      <th key={h} className={i >= 2 ? "text-right" : undefined}>
                        {h}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {filteredItems.map((item, i) => {
                    const catIdx = categoryData.findIndex((c) => c.name === item.category);
                    return (
                      <tr key={i}>
                        <td>
                          <span className="inline-flex items-center gap-2">
                            <span
                              className="h-2 w-2 rounded-full shrink-0"
                              style={{ background: CAT_COLORS[catIdx >= 0 ? catIdx % CAT_COLORS.length : 0] }}
                            />
                            {item.item_name}
                          </span>
                        </td>
                        <td className="text-xs text-muted-foreground">{item.category}</td>
                        <td className="text-right font-data text-xs">
                          {formatEngineeringQty(item.quantity, item.unit, preferences.units)}
                        </td>
                        <td className="text-right font-data text-xs">
                          {item.rate == null || !Number.isFinite(item.rate)
                            ? <span className="text-warning-text">Unknown (rate missing)</span>
                            : formatMoney(item.rate, displayCurrency, { compact: false, decimals: 2, convertFrom: item.currency || sourceCurrency })}
                        </td>
                        <td className="text-right font-medium font-data">
                          {item.rate == null || !Number.isFinite(item.rate) || (item.pricing_status === "unknown" && item.amount == null)
                            ? <span className="text-warning-text">Unknown (rate missing)</span>
                            : formatMoney(item.amount ?? item.quantity * item.rate, displayCurrency, { compact: false, decimals: 2, convertFrom: item.currency || sourceCurrency })}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
                <tfoot className="border-t border-border bg-background/95">
                  <tr className="font-semibold text-foreground">
                    <td colSpan={4} className="text-right py-2.5">
                      {isPartialTotal ? `Partial subtotal (${displayCurrency})` : `Subtotal (${displayCurrency})`}
                    </td>
                    <td className="text-right py-2.5 font-data text-primary">
                      {formatMoney(lineSubtotal, displayCurrency, { compact: false, decimals: 2, convertFrom: sourceCurrency })}
                    </td>
                  </tr>
                </tfoot>
              </table>
            </TableScrollRegion>
          </GlassCard>
        </>
      )}
    </ProjectResultShell>
  );
}
