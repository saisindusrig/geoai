"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  LabelList,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Box, Download, GitCompare, Layers, Save, Package, Shovel } from "lucide-react";
import { ProjectError, ProjectLoading } from "@/components/layout/ProjectHeader";
import ScenarioSelector from "@/components/scenarios/ScenarioSelector";
import ChartCard from "@/components/project-results/ChartCard";
import CostRangeCards from "@/components/project-results/CostRangeCards";
import MetricCard from "@/components/project-results/MetricCard";
import ProjectResultShell from "@/components/project-results/ProjectResultShell";
import ResultPageHeader from "@/components/project-results/ResultPageHeader";
import EmptyState from "@/components/ui/empty-state";
import { GlassCard } from "@/components/ui/glass-card";
import { ContentSkeleton, InlineSpinner } from "@/components/ui/loading-feedback";
import { Button } from "@/components/ui/button";
import { DownloadButton } from "@/components/ui/download-button";
import { Tabs } from "@/components/ui/tabs";
import { TableScrollRegion } from "@/components/ui/table-scroll-region";
import { useProjectData } from "@/hooks/useProjectData";
import { useUnsavedChanges } from "@/hooks/useUnsavedChanges";
import { api } from "@/lib/api";
import { CHART } from "@/lib/chart-theme";
import { toast } from "@/lib/toast";
import { NumberField } from "@/components/model-editor/NumberField";
import type { LineItem, QuantityEstimate } from "@/lib/types";
import { formatCurrency } from "@/lib/utils";

const PHASES = ["all", "foundation", "structure", "road", "pipeline", "finishing"] as const;

const PHASE_TOKENS: Record<Exclude<(typeof PHASES)[number], "all">, string[]> = {
  foundation: ["earthwork", "foundation", "excav", "backfill", "pile", "footing", "subgrade"],
  structure: ["concrete", "steel", "formwork", "cement", "rebar", "girder", "pier", "deck", "slab", "column", "beam", "structure"],
  road: ["road", "asphalt", "pavement", "wmm", "base", "shoulder", "safety", "barrier"],
  pipeline: ["pipeline", "pipe", "bedding", "manhole", "trench", "drain"],
  finishing: ["finishing", "safety", "barrier", "parapet", "lighting", "railing", "paint", "facade", "signage"],
};

function serializeBoqBaseline(list: LineItem[]): string {
  return JSON.stringify(list.map((i) => ({ c: i.item_code, q: Number(i.quantity), r: Number(i.rate) })));
}

export default function EstimatePage() {
  const params = useParams<{ id: string }>();
  const projectId = Number(params.id);
  return <EstimateContent key={params.id} projectId={projectId} />;
}

function EstimateContent({projectId}:{projectId:number}) {
  const { project, scenarios, scenarioSummaries, scenario, selectScenario, summaryStats, loading, error, load } =
    useProjectData(projectId);
  const scenarioId = scenario?.id;
  const scopeKey = `${projectId}:${scenarioId ?? "none"}`;
  const currentScope = useRef(scopeKey);
  useLayoutEffect(()=>{currentScope.current=scopeKey;},[scopeKey]);
  const alive = useRef(true);
  useEffect(()=>{alive.current=true;return()=>{alive.current=false;};},[]);
  const savingRef = useRef(false);
  const [saving, setSaving] = useState(false);
  const [estimateLoading, setEstimateLoading] = useState(true);
  const [retryVersion, setRetryVersion] = useState(0);
  const [loadedScope, setLoadedScope] = useState("");
  const [loadedEstimate, setEstimate] = useState<QuantityEstimate | null>(null);
  const [loadedItems, setItems] = useState<LineItem[]>([]);
  const estimate = loadedScope === scopeKey ? loadedEstimate : null;
  const items = useMemo(()=>loadedScope === scopeKey ? loadedItems : [],[loadedScope,scopeKey,loadedItems]);
  const [pendingNumbers, setPendingNumbers] = useState<Set<string>>(new Set());
  const [savedBaseline, setSavedBaseline] = useState<string>("");
  const dirty = useMemo(
    () => loadedScope === scopeKey && savedBaseline !== "" && serializeBoqBaseline(items) !== savedBaseline,
    [loadedScope, scopeKey, savedBaseline, items],
  );
  useUnsavedChanges(dirty || pendingNumbers.size > 0);
  const [loadErr, setLoadErr] = useState("");
  const [phase, setPhase] = useState<(typeof PHASES)[number]>("all");

  useEffect(() => {
    let cancelled = false;
    queueMicrotask(() => { if (!cancelled) setEstimateLoading(true); });
    if (!scenarioId) {
      queueMicrotask(()=>{if(!cancelled){setEstimate(null);setItems([]);setSavedBaseline("");setLoadedScope(scopeKey);setLoadErr("");setEstimateLoading(false);setPendingNumbers(new Set());}});
      return ()=>{cancelled=true;};
    }
    const qs = `?scenario_id=${scenarioId}`;
    api
      .getOptional<QuantityEstimate>(`/api/projects/${projectId}/estimates${qs}`)
      .then((e) => {
        if (!cancelled) {
          if (e && e.design_scenario_id !== scenarioId) throw new Error("BOQ scenario identity does not match the selected design.");
          setEstimate(e);
          const nextItems = e?.line_items ?? [];
          setItems(nextItems);
          setSavedBaseline(serializeBoqBaseline(nextItems));
          setLoadedScope(scopeKey);
          setPendingNumbers(new Set());
          setLoadErr("");
        }
      })
      .catch((e) => {
        if (!cancelled) {
          setLoadErr(String(e instanceof Error ? e.message : e));
          setEstimate(null);
          setItems([]);
          setLoadedScope(scopeKey);
          setPendingNumbers(new Set());
        }
      }).finally(() => { if (!cancelled) setEstimateLoading(false); });
    return () => {
      cancelled = true;
    };
  }, [projectId, scenarioId, scopeKey, retryVersion]);

  const filteredItems = useMemo(() => {
    if (phase === "all") return items;
    const tokens = PHASE_TOKENS[phase];
    return items.filter((i) => {
      const hay = `${i.category} ${i.item_name} ${i.item_code}`.toLowerCase();
      return tokens.some((token) => hay.includes(token));
    });
  }, [items, phase]);

  const categorySubtotals = useMemo(() => {
    const map = new Map<string, number>();
    for (const item of filteredItems) {
      map.set(item.category, (map.get(item.category) ?? 0) + item.quantity * item.rate);
    }
    return [...map.entries()].sort((a, b) => b[1] - a[1]);
  }, [filteredItems]);

  const footerTotal = useMemo(
    () => filteredItems.reduce((s, i) => s + i.quantity * i.rate, 0),
    [filteredItems],
  );

  const totalSteelKg = (estimate?.steel_kg ?? 0) + (estimate?.rebar_kg ?? 0);

  const tierBreakdown = useMemo(() => {
    const sums = { foundation: 0, structure: 0, steelRebar: 0, finishes: 0 };
    for (const item of items) {
      const amount = item.quantity * item.rate;
      const cat = item.category.toLowerCase();
      if (cat === "earthwork" || item.item_code === "CONC-M10-PCC" || item.item_code === "CONC-PILE") {
        sums.foundation += amount;
      } else if (cat === "steel" || item.item_code.includes("STEEL")) {
        sums.steelRebar += amount;
      } else if (cat === "concrete") {
        sums.structure += amount;
      } else {
        sums.finishes += amount;
      }
    }
    return sums;
  }, [items]);

  const materialChart = useMemo(() => {
    if (!estimate) return [];
    const totalSteel = (estimate.steel_kg ?? 0) + (estimate.rebar_kg ?? 0);
    const entries = [
      { name: "Cement (bags)", label: "Cement", raw: estimate.cement_bags, unit: "bags" },
      { name: "Steel & Rebar (kg)", label: "Steel & Rebar", raw: totalSteel, unit: "kg" },
      { name: "Concrete (m³)", label: "Concrete", raw: estimate.concrete_m3, unit: "m³" },
      { name: "Excavation (m³)", label: "Excavation", raw: estimate.excavation_m3, unit: "m³" },
    ];
    const maxLog = Math.max(...entries.map((entry) => Math.log10(Math.max(0, entry.raw) + 1)), 1);
    return entries.map((entry) => ({
      ...entry,
      scaled: entry.raw > 0 ? Math.max(14, Math.round((Math.log10(entry.raw + 1) / maxLog) * 100)) : 0,
      display: entry.raw.toLocaleString(),
      tooltipDisplay: `${entry.raw.toLocaleString()} ${entry.unit}`,
    }));
  }, [estimate]);

  const updateItem = (i: number, field: "quantity" | "rate", value: number) => {
    setItems((prev) =>
      prev.map((item, idx) => (idx === i ? { ...item, [field]: value, amount: 0 } : item)),
    );
  };

  const save = async () => {
    if (!estimate || savingRef.current || pendingNumbers.size || !dirty) return;
    savingRef.current = true;
    setSaving(true);
    const key = scopeKey;
    try {
      const updated = await api.put<QuantityEstimate>(`/api/projects/${projectId}/estimates/${estimate.id}/line-items`, { line_items: items });
      if (!alive.current || currentScope.current !== key) return;
      if (updated.id !== estimate.id || updated.design_scenario_id !== scenarioId) throw new Error("BOQ Save response identity did not match. Reload before retrying; your draft is retained.");
      setEstimate(updated);
      setItems(updated.line_items);
      setSavedBaseline(serializeBoqBaseline(updated.line_items));
      toast("BOQ saved",{variant:"success"});
    } catch (reason) {
      if (alive.current && currentScope.current === key) toast(reason instanceof Error ? reason.message : "BOQ Save failed; your draft is retained.",{variant:"error"});
    } finally { savingRef.current = false; if(alive.current && currentScope.current===key)setSaving(false); }
  };

  const numericPending = (key: string, pending: boolean) => setPendingNumbers(previous=>{
    const next=new Set(previous);if(pending)next.add(key);else next.delete(key);return next;
  });

  const calc = scenario?.design_output_json?.calculated;
  const cost = calc?.cost_summary;

  if (loading) return <ProjectLoading />;
  if (error || !project) return <ProjectError error={error || "Not found"} onRetry={load} />;

  return (
    <ProjectResultShell projectId={projectId} stats={summaryStats}>
      <ResultPageHeader
        title="Material Estimation & BOQ"
        subtitle="Preliminary quantity takeoff and bill of quantities for the selected design scenario."
        status={estimate ? "Recorded planning estimate" : "No recorded estimate"}
        statusVariant={estimate ? "success" : "warning"}
        actions={
          <>
            {(dirty || pendingNumbers.size > 0) && (
              <Button size="sm" className="gap-1.5 " onClick={save} disabled={saving || pendingNumbers.size > 0} aria-busy={saving}>
                {saving ? <InlineSpinner /> : <Save className="h-3.5 w-3.5" />}
                {saving ? "Saving BOQ…" : "Save BOQ"}
              </Button>
            )}
            <Link href={`/projects/${projectId}/scenarios`}>
              <Button size="sm" variant="secondary" className="gap-1.5">
                <GitCompare className="h-3.5 w-3.5" />
                Compare
              </Button>
            </Link>
            <DownloadButton disabled={!estimate || estimateLoading || dirty || saving || pendingNumbers.size > 0} path={`/api/projects/${projectId}/exports/csv?scenario_id=${scenarioId}`} filename={`boq_project_${projectId}_scenario_${scenarioId}.csv`} size="sm" variant="secondary" className="gap-1.5"><Download className="h-3.5 w-3.5" />Export saved CSV</DownloadButton>
          </>
        }
      />

      <div className="max-w-xs">
        <ScenarioSelector
          projectId={projectId}
          scenarios={scenarios}
          selectedId={scenario?.id ?? null}
          disabled={saving}
          onSelect={(s) => {
            if (savingRef.current || ((dirty || pendingNumbers.size > 0) && !window.confirm("Discard unsaved BOQ edits and switch scenarios?"))) return;
            const summary = scenarioSummaries.find((x) => x.scenario_id === s.id);
            if (summary) void selectScenario(summary).then(selected=>{if(selected && alive.current){setPendingNumbers(new Set());}}).catch(reason=>{if(alive.current)toast(reason instanceof Error ? reason.message : "Scenario could not be opened. Draft retained.",{variant:"error"});});
          }}
        />
      </div>

      <div className="overflow-x-auto scrollbar-none -mx-1 px-1">
        <Tabs
          tabs={PHASES.map((p) => ({
            id: p,
            label: p === "all" ? "All Phases" : p.charAt(0).toUpperCase() + p.slice(1),
          }))}
          active={phase}
          onChange={(id) => { if (!pendingNumbers.size) setPhase(id as typeof phase); }}
          className="min-w-max"
        />
      </div>
      {pendingNumbers.size > 0 && <p role="status" className="text-sm text-warning-text">Confirm each numeric field with Enter or restore it with Escape before saving or changing filters. Blank and invalid values are not converted to zero.</p>}

      {estimateLoading && <ContentSkeleton label="Loading BOQ…" layout="rows" />}
      {!estimateLoading && !estimate && !loadErr && <EmptyState icon={Package} title="No BOQ available yet" description="This scenario has no saved quantity estimate. Generate an estimate in the workspace to continue." />}
      {!estimateLoading && loadErr && (
        <GlassCard className="p-6">
          <EmptyState
            icon={Package}
            title="No BOQ available yet"
            description={loadErr}
          />
          <Button variant="outline" onClick={() => setRetryVersion(value => value + 1)}>Retry BOQ</Button>
        </GlassCard>
      )}

      {!estimateLoading && estimate && (
        <>
          <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
            <MetricCard label="Concrete" value={estimate.concrete_m3.toLocaleString()} unit="m³" icon={Layers} />
            <MetricCard label="Cement" value={estimate.cement_bags.toLocaleString()} unit="bags" icon={Box} />
            <MetricCard label="Steel & Rebar" value={totalSteelKg.toLocaleString()} unit="kg" icon={Layers} />
            <MetricCard label="Excavation" value={estimate.excavation_m3.toLocaleString()} unit="m³" icon={Shovel} />
            <MetricCard
              label="Total Cost"
              value={formatCurrency(estimate.total_cost_estimate, cost?.currency)}
              highlight
            />
          </div>

          <div className="grid grid-cols-2 md:grid-cols-4 gap-3" aria-label="Tier cost breakdown">
            {[
              ["Subsurface & Foundation", tierBreakdown.foundation],
              ["Primary Core & Slabs", tierBreakdown.structure],
              ["Rebar & Structural Steel", tierBreakdown.steelRebar],
              ["Road, Pipeline & Finishes", tierBreakdown.finishes],
            ].map(([label, amount]) => (
              <GlassCard key={String(label)} className="px-3.5 py-2.5">
                <p className="text-[11px] font-medium text-muted-foreground">{String(label)}</p>
                <p className="mt-1 font-data text-sm font-semibold text-foreground">
                  {formatCurrency(Number(amount), cost?.currency)}
                </p>
              </GlassCard>
            ))}
          </div>

          <div className="grid gap-6 lg:grid-cols-2 lg:items-stretch">
            <ChartCard
              title="Material quantities"
              subtitle="Preliminary takeoff by material (log-scaled bar heights; exact quantities & units shown)"
            >
              <ResponsiveContainer width="100%" height={224}>
                <BarChart data={materialChart} margin={{ top: 24, right: 12, left: 12, bottom: 4 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke={CHART.grid} vertical={false} />
                  <XAxis dataKey="name" tick={{ fontSize: 10, fill: CHART.tick }} axisLine={false} tickLine={false} />
                  <YAxis domain={[0, 120]} hide />
                  <Tooltip
                    contentStyle={CHART.tooltip}
                    formatter={(_v, _n, p) => {
                      const payload = p?.payload as { tooltipDisplay?: string; label?: string } | undefined;
                      return [payload?.tooltipDisplay ?? "0", payload?.label ?? "Qty"];
                    }}
                  />
                  <Bar dataKey="scaled" fill={CHART.accent} radius={[6, 6, 0, 0]} maxBarSize={52}>
                    <LabelList dataKey="display" position="top" fontSize={10} fill={CHART.tick} />
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </ChartCard>

            {cost ? (
              <CostRangeCards
                low={cost.total_low}
                medium={cost.total_medium}
                high={cost.total_high}
                currency={cost.currency}
              />
            ) : (
              <GlassCard className="p-6 flex items-center justify-center">
                <p className="text-sm text-muted-foreground">Cost range appears after design generation.</p>
              </GlassCard>
            )}
          </div>

          <GlassCard className="overflow-hidden">
            <div className="border-b border-border px-4 py-3 flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="text-sm font-semibold text-foreground">Bill of quantities</h3>
                <p className="text-[11px] text-muted-foreground mt-0.5">
                  Rates are preliminary — replace with project-specific schedule of rates.
                </p>
              </div>
            </div>
            <TableScrollRegion label="BOQ line items">
              <table className="data-table w-full min-w-[880px]">
                <thead>
                  <tr>
                    {["Code", "Item", "Category", "Qty", "Unit", "Rate", "Source", "Amount"].map((h, i) => (
                      <th key={h} className={i >= 3 ? "text-right" : undefined}>
                        {h}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {filteredItems.length === 0 ? (
                    <tr>
                      <td colSpan={8} className="py-8 text-center text-xs text-muted-foreground">
                        No BOQ line items in this phase. Select &ldquo;All Phases&rdquo; to view all items.
                      </td>
                    </tr>
                  ) : filteredItems.map((item) => {
                    const idx = items.indexOf(item);
                    return (
                      <tr key={`${estimate.id}:${idx}`}>
                        <td className="font-mono text-xs">{item.item_code}</td>
                        <td>{item.item_name}</td>
                        <td className="text-xs text-muted-foreground">{item.category}</td>
                        <td className="text-right">
                          <NumberField
                            disabled={saving}
                            label={`Quantity · ${item.item_name} (${item.unit})`}
                            hideLabel
                            min={0}
                            inputClassName="ml-auto w-28 text-right"
                            value={item.quantity}
                            onChange={value => updateItem(idx, "quantity", value)}
                            onPendingChange={pending=>numericPending(`${idx}:quantity`,pending)}
                          />
                        </td>
                        <td className="text-right text-xs">{item.unit}</td>
                        <td className="text-right">
                          <NumberField
                            disabled={saving}
                            label={`Rate · ${item.item_name} (INR/${item.unit})`}
                            hideLabel
                            min={0}
                            inputClassName="ml-auto w-28 text-right"
                            value={item.rate}
                            onChange={value => updateItem(idx, "rate", value)}
                            onPendingChange={pending=>numericPending(`${idx}:rate`,pending)}
                          />
                        </td>
                        <td className="text-[10px] text-muted-foreground">
                          {(item as LineItem & { rate_source?: string }).rate_source ?? "Rate library"}
                        </td>
                        <td className="text-right font-medium font-data">
                          {(item.quantity * item.rate).toLocaleString(undefined, { maximumFractionDigits: 0 })}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
                <tfoot className="bg-background/95 border-t border-border">
                  {categorySubtotals.map(([cat, amt]) => (
                    <tr key={cat} className="text-xs text-muted-foreground">
                      <td colSpan={6} className="text-right py-1.5">
                        {cat} subtotal
                      </td>
                      <td />
                      <td className="text-right font-medium text-foreground-secondary py-1.5">
                        {amt.toLocaleString(undefined, { maximumFractionDigits: 0 })}
                      </td>
                    </tr>
                  ))}
                  <tr className="font-semibold text-foreground">
                    <td colSpan={6} className="text-right py-2.5">
                      Phase total
                    </td>
                    <td />
                    <td className="text-right py-2.5 font-data text-primary">
                      {footerTotal.toLocaleString(undefined, { maximumFractionDigits: 0 })}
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
