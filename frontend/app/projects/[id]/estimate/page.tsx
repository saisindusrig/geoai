"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Box, Download, GitCompare, Layers, Save, Package, Shovel } from "lucide-react";
import { ProjectError, ProjectLoading } from "@/components/layout/ProjectHeader";
import ScenarioSelector from "@/components/scenarios/ScenarioSelector";
import MetricCard from "@/components/project-results/MetricCard";
import ProjectResultShell from "@/components/project-results/ProjectResultShell";
import ReadinessAndOwnerBanner from "@/components/project-results/ReadinessAndOwnerBanner";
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
import { toast } from "@/lib/toast";
import { NumberField } from "@/components/model-editor/NumberField";
import type { LineItem, QuantityEstimate, ScenarioSummary } from "@/lib/types";
import { formatBoqAmount, fromMinorUnits, lineMinorUnits, percentMinorUnits } from "@/lib/boq-money";
import { formatEngineeringQty, formatMoney, fxDisclosureText, normalizeCurrency } from "@/lib/engineering-format";
import { useUserPreferences } from "@/lib/user-preferences";

const PHASES = ["all", "foundation", "structure", "road", "pipeline", "finishing"] as const;

const PHASE_TOKENS: Record<Exclude<(typeof PHASES)[number], "all">, string[]> = {
  foundation: ["earthwork", "foundation", "excav", "backfill", "pile", "footing", "subgrade"],
  structure: ["concrete", "steel", "formwork", "cement", "rebar", "girder", "pier", "deck", "slab", "column", "beam", "structure"],
  road: ["road", "asphalt", "pavement", "wmm", "base", "shoulder", "safety", "barrier"],
  pipeline: ["pipeline", "pipe", "bedding", "manhole", "trench", "drain"],
  finishing: ["finishing", "safety", "barrier", "parapet", "lighting", "railing", "paint", "facade", "signage"],
};

const RATE_SOURCE_LABELS: Record<string, string> = {
  rate_library: "Rate library",
  planning_default: "Planning default",
  manual_override: "Manual override",
  unit_mismatch: "Unit mismatch",
  unpriced: "Unpriced",
};

function serializeBoqBaseline(list: LineItem[]): string {
  return JSON.stringify(list.map((i) => ({ c: i.item_code, q: Number(i.quantity), r: i.rate == null ? null : Number(i.rate) })));
}

export default function EstimatePage() {
  const params = useParams<{ id: string }>();
  const projectId = Number(params.id);
  return <EstimateContent key={params.id} projectId={projectId} />;
}

function EstimateContent({projectId}:{projectId:number}) {
  const { project, scenarios, scenarioSummaries, scenario, selectScenario, summaryStats, loading, error, load } =
    useProjectData(projectId);
  const { preferences } = useUserPreferences();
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
  const [pendingScenarioSwitch, setPendingScenarioSwitch] = useState<ScenarioSummary | null>(null);
  const switchDialogRef = useRef<HTMLDivElement>(null);
  const switchCancelRef = useRef<HTMLButtonElement>(null);
  const switchReturnFocusRef = useRef<HTMLElement | null>(null);

  const closeScenarioConfirm = () => {
    setPendingScenarioSwitch(null);
    const prev = switchReturnFocusRef.current;
    switchReturnFocusRef.current = null;
    window.setTimeout(() => prev?.focus(), 0);
  };

  useEffect(() => {
    if (!pendingScenarioSwitch) return;
    switchCancelRef.current?.focus();
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        closeScenarioConfirm();
        return;
      }
      if (event.key !== "Tab") return;
      const controls = switchDialogRef.current?.querySelectorAll<HTMLElement>(
        "button:not([disabled]), [href], input:not([disabled]), select:not([disabled])",
      );
      if (!controls?.length) return;
      const first = controls[0];
      const last = controls[controls.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [pendingScenarioSwitch]);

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

  const quantifiedRows = useMemo(() => items.map((item, index) => {
    const isUnknown = item.rate == null || !Number.isFinite(item.rate) || item.pricing_status === "unknown";
    const minorUnits = isUnknown
      ? null
      : !dirty && item.amount != null && Number.isFinite(item.amount) && item.amount >= 0
        ? lineMinorUnits(item.amount)
        : lineMinorUnits(item.quantity, item.rate);
    return { item, index, minorUnits };
  }), [items, dirty]);

  const filteredRows = useMemo(() => {
    if (phase === "all") return quantifiedRows;
    const tokens = PHASE_TOKENS[phase];
    return quantifiedRows.filter(({ item }) => {
      const hay = `${item.category} ${item.item_name} ${item.item_code}`.toLowerCase();
      return tokens.some((token) => hay.includes(token));
    });
  }, [quantifiedRows, phase]);

  const { categorySubtotals, filteredSubtotal } = useMemo(() => {
    const subtotals = new Map<string, bigint>();
    let total = BigInt(0);
    for (const { item, minorUnits } of filteredRows) {
      if (minorUnits === null) continue;
      subtotals.set(item.category, (subtotals.get(item.category) ?? BigInt(0)) + minorUnits);
      total += minorUnits;
    }
    return { categorySubtotals: [...subtotals.entries()].sort((a, b) => Number(b[1] - a[1])), filteredSubtotal: total };
  }, [filteredRows]);

  const contingencyPercent = estimate?.cost_summary?.contingency_percent ?? preferences.contingencyPct;
  const designPercent = estimate?.cost_summary?.design_survey_approval_percent ?? 6;
  const directCost = quantifiedRows.reduce((total, row) => total + (row.minorUnits ?? BigInt(0)), BigInt(0));
  const contingency = percentMinorUnits(directCost, contingencyPercent) ?? BigInt(0);
  const designAllowance = percentMinorUnits(directCost, designPercent) ?? BigInt(0);
  const planningTotal = directCost + contingency + designAllowance;
  const totalSteelKg = (estimate?.steel_kg ?? 0) + (estimate?.rebar_kg ?? 0);
  const missingRateCount = items.filter((item) => item.rate == null || item.amount == null || item.pricing_status === "unknown").length;
  const zeroRateCount = items.filter((item) => item.quantity > 0 && item.rate === 0).length;
  const unpricedCount = missingRateCount + zeroRateCount;
  const currency = normalizeCurrency(items[0]?.currency || estimate?.cost_summary?.currency || summaryStats.currency || "INR");
  const mixedCurrency = items.some((item) => normalizeCurrency(item.currency || "INR") !== currency);
  const displayCurrency = preferences.currency;
  const fxNote = !mixedCurrency ? fxDisclosureText(currency, displayCurrency) : null;
  const displaySum = (amount: number | null | undefined) =>
    formatMoney(amount, displayCurrency, { compact: false, decimals: 2, convertFrom: currency });
  const recordedMinor = estimate ? lineMinorUnits(estimate.total_cost_estimate) : null;
  const recordedTotalDiffers = estimate && items.length > 0 && !dirty &&
    recordedMinor !== null && recordedMinor !== planningTotal;

  const currentTotal = mixedCurrency || unpricedCount || !estimate
    ? undefined
    : items.length ? (fromMinorUnits(planningTotal) ?? undefined) : estimate.total_cost_estimate;

  const updateItem = (i: number, field: "quantity" | "rate", value: number | null) => {
    setItems((previous) => previous.map((item, index) => {
      if (index !== i) return item;
      const original = estimate?.line_items[i];
      if (field === "quantity") {
        const nextQty = value ?? 0;
        const nextAmount = item.rate == null ? null : fromMinorUnits(lineMinorUnits(nextQty, item.rate));
        const nextItem: LineItem = { ...item, quantity: nextQty, amount: nextAmount };
        if (nextAmount == null) nextItem.pricing_status = "unknown";
        else if ("pricing_status" in nextItem) nextItem.pricing_status = "priced";
        return nextItem;
      }
      const nextRate = value;
      const rateSource = nextRate === original?.rate
        ? original?.rate_source
        : nextRate === null
          ? "unpriced"
          : "manual_override";
      const nextItem: LineItem = { ...item, rate: nextRate };
      if (rateSource === undefined) delete nextItem.rate_source;
      else nextItem.rate_source = rateSource;
      nextItem.rate_region = nextRate === original?.rate ? original?.rate_region : undefined;
      nextItem.rate_updated_at = nextRate === original?.rate ? original?.rate_updated_at : undefined;
      const nextAmount = nextRate == null ? null : fromMinorUnits(lineMinorUnits(nextItem.quantity, nextRate));
      nextItem.amount = nextAmount;
      if (nextAmount == null) nextItem.pricing_status = "unknown";
      else if ("pricing_status" in nextItem) nextItem.pricing_status = "priced";
      return nextItem;
    }));
  };

  const save = async () => {
    if (!estimate || savingRef.current || pendingNumbers.size || mixedCurrency || !dirty) return;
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

  const performScenarioSwitch = (summary: ScenarioSummary) => {
    void selectScenario(summary)
      .then((selected) => {
        if (selected && alive.current) {
          setPendingNumbers(new Set());
        }
      })
      .catch((reason) => {
        if (alive.current) {
          toast(
            reason instanceof Error ? reason.message : "Scenario could not be opened. Draft retained.",
            { variant: "error" },
          );
        }
      });
  };

  const revisionId = scenario?.design_output_json?.editable_model_revision_id ?? null;
  const revisionNumber = scenario?.design_output_json?.editable_model_revision_number ?? null;
  const csvExportPath = `/api/projects/${projectId}/exports/csv?scenario_id=${scenarioId}${revisionId != null ? `&revision_id=${revisionId}` : ""}`;

  if (loading) return <ProjectLoading />;
  if (error || !project) return <ProjectError error={error || "Not found"} onRetry={load} />;

  return (
    <ProjectResultShell projectId={projectId} maxWidth="max-w-none" stats={{ ...summaryStats, totalCost: currentTotal, currency }}>
      <ResultPageHeader
        title="Material Estimation & BOQ"
        subtitle="Preliminary quantity takeoff and bill of quantities for the selected design scenario."
        status={estimate ? "Recorded planning estimate" : "No recorded estimate"}
        statusVariant={estimate ? "success" : "warning"}
        actions={
          <>
            {(dirty || pendingNumbers.size > 0) && (
              <Button size="sm" className="gap-1.5 " onClick={save} disabled={saving || mixedCurrency || pendingNumbers.size > 0} aria-busy={saving}>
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
            <DownloadButton disabled={!estimate || estimateLoading || dirty || saving || pendingNumbers.size > 0} path={csvExportPath} filename={`boq_project_${projectId}_scenario_${scenarioId}.csv`} size="sm" variant="secondary" className="gap-1.5"><Download className="h-3.5 w-3.5" />Export saved CSV</DownloadButton>
          </>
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
          disabled={saving}
          onSelect={(s) => {
            if (savingRef.current) return;
            const summary = scenarioSummaries.find((x) => x.scenario_id === s.id);
            if (!summary) return;
            if (dirty || pendingNumbers.size > 0) {
              switchReturnFocusRef.current = document.activeElement as HTMLElement | null;
              setPendingScenarioSwitch(summary);
              return;
            }
            performScenarioSwitch(summary);
          }}
        />
      </div>

      {pendingScenarioSwitch && (
        <div
          className="fixed inset-0 z-[120] flex items-center justify-center bg-background/70 p-4 backdrop-blur-xs"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) closeScenarioConfirm();
          }}
        >
          <div
            ref={switchDialogRef}
            role="dialog"
            aria-modal="true"
            aria-labelledby="boq-switch-confirm-title"
            aria-describedby="boq-switch-confirm-desc"
            onMouseDown={(event) => event.stopPropagation()}
            className="w-full max-w-md rounded-xl border border-border bg-card p-5 text-foreground shadow-lg"
          >
            <h2 id="boq-switch-confirm-title" className="text-base font-semibold text-foreground">
              Discard unsaved BOQ edits?
            </h2>
            <p id="boq-switch-confirm-desc" className="mt-2 text-xs leading-relaxed text-muted-foreground">
              Switching to <strong className="text-foreground">{pendingScenarioSwitch.name ?? `Scenario #${pendingScenarioSwitch.scenario_id}`}</strong> will discard your unsaved quantity and rate edits.
            </p>
            <div className="mt-4 flex items-center justify-end gap-2">
              <Button ref={switchCancelRef} type="button" variant="secondary" size="sm" onClick={closeScenarioConfirm}>
                Keep editing
              </Button>
              <Button
                type="button"
                size="sm"
                onClick={() => {
                  const target = pendingScenarioSwitch;
                  setPendingScenarioSwitch(null);
                  switchReturnFocusRef.current = null;
                  performScenarioSwitch(target);
                }}
              >
                Discard edits &amp; switch
              </Button>
            </div>
          </div>
        </div>
      )}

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
          <section aria-labelledby="planning-cost-heading">
            <h2 id="planning-cost-heading" className="mb-2 text-sm font-semibold">
              Planning cost{!mixedCurrency && ` · ${displayCurrency}`}
              {fxNote && <span className="ml-2 text-[11px] font-normal text-muted-foreground">{fxNote}</span>}
            </h2>
            {mixedCurrency ? (
              <p role="alert" className="text-sm text-warning-text">Rows use multiple currencies. A combined total requires rates in one currency.</p>
            ) : items.length === 0 ? (
              <div>
                <MetricCard label="Recorded planning total" value={displaySum(estimate.total_cost_estimate)} highlight />
                <p className="mt-2 text-xs text-muted-foreground">This estimate has a saved total and no itemized BOQ.</p>
              </div>
            ) : (
              <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
                <MetricCard label="Direct BOQ subtotal" value={displaySum(fromMinorUnits(directCost))} />
                <MetricCard label={`Contingency · ${contingencyPercent}%`} value={displaySum(fromMinorUnits(contingency))} />
                <MetricCard label={`Design, survey & approvals · ${designPercent}%`} value={displaySum(fromMinorUnits(designAllowance))} />
                <MetricCard label={unpricedCount ? "Partial planning total" : "Planning total"} value={displaySum(fromMinorUnits(planningTotal))} highlight />
              </div>
            )}
            {missingRateCount > 0 && (
              <p role="status" className="mt-2 text-sm text-warning-text">
                {missingRateCount} {missingRateCount === 1 ? "item has" : "items have"} an unknown (missing) rate and {missingRateCount === 1 ? "is" : "are"} excluded from this partial planning total.
              </p>
            )}
            {zeroRateCount > 0 && (
              <p role="status" className="mt-2 text-sm text-warning-text">
                {zeroRateCount} {zeroRateCount === 1 ? "item has" : "items have"} a quantity and a zero rate. Review these items before relying on the total.
              </p>
            )}
            {recordedTotalDiffers && !mixedCurrency && (
              <p className="mt-2 text-xs text-muted-foreground">
                The saved estimate records {formatBoqAmount(estimate.total_cost_estimate, currency)} {currency}
                {fxNote ? ` (${displaySum(estimate.total_cost_estimate)})` : ""}. The breakdown above applies the displayed allowances to its saved line amounts.
              </p>
            )}
          </section>

          <GlassCard className="estimate-boq @container/estimate-boq overflow-clip">
            <div className="border-b border-border px-4 py-3 flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="text-sm font-semibold text-foreground">Bill of quantities</h3>
                <p className="text-[11px] text-muted-foreground mt-0.5">
                  Line amount = quantity × unit rate, rounded to two decimals. Enter current project rates in the stated units.
                </p>
              </div>
            </div>
            <TableScrollRegion label="BOQ line items" className="@[900px]/estimate-boq:overflow-visible">
              <table className="data-table w-full min-w-[900px]" style={{ overflow: "visible" }}>
                <thead>
                  <tr>
                    {["Code", "Item", "Category", "Qty", "Unit", "Rate / unit", "Rate source", mixedCurrency ? "Amount" : `Amount (${items.length ? currency : displayCurrency})`].map((h, i) => (
                      <th key={h} className={i >= 3 ? "text-right" : undefined}>
                        {h}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {filteredRows.length === 0 ? (
                    <tr>
                      <td colSpan={8} className="py-8 text-center text-xs text-muted-foreground">
                        {items.length ? "No BOQ line items match this phase." : "No itemized BOQ is saved for this estimate."}
                      </td>
                    </tr>
                  ) : filteredRows.map(({ item, index: idx, minorUnits }) => {
                    return (
                      <tr key={`${estimate.id}:${idx}`}>
                        <td className="font-mono text-xs">{item.item_code}</td>
                        <td>
                          {item.item_name}
                          {item.assumption && <p className="mt-0.5 text-xs text-muted-foreground">{item.assumption}</p>}
                        </td>
                        <td className="text-xs text-muted-foreground">{item.category}</td>
                        <td className="text-right">
                          <NumberField
                            disabled={saving}
                            label={`Quantity · ${item.item_name} (${item.unit})`}
                            hideLabel
                            preservePrecision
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
                            label={`Rate · ${item.item_name} (${item.currency || "INR"}/${item.unit})`}
                            hideLabel
                            preservePrecision
                            allowNull
                            placeholder="Unknown"
                            min={0}
                            inputClassName="ml-auto w-28 text-right"
                            value={item.rate}
                            onChange={value => updateItem(idx, "rate", value)}
                            onPendingChange={pending=>numericPending(`${idx}:rate`,pending)}
                          />
                        </td>
                        <td className="text-[10px] text-muted-foreground">
                          {RATE_SOURCE_LABELS[item.rate_source ?? ""] ?? item.rate_source ?? (item.rate == null ? "Unknown (rate missing)" : item.quantity > 0 && item.rate === 0 ? "Unpriced" : "Legacy rate")}
                          {item.rate_region && <p>{item.rate_region}</p>}
                          {item.rate_updated_at && <p>Updated {item.rate_updated_at.slice(0, 10)}</p>}
                        </td>
                        <td className="text-right font-medium font-data">
                          {minorUnits === null
                            ? <span className="text-warning-text">Unknown (rate missing)</span>
                            : `${formatBoqAmount(fromMinorUnits(minorUnits), item.currency || currency)}${mixedCurrency ? ` ${item.currency || "INR"}` : ""}`}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
                {!mixedCurrency && <tfoot className="bg-background/95 border-t border-border">
                  {categorySubtotals.map(([cat, amt]) => (
                    <tr key={cat} className="text-xs text-muted-foreground">
                      <td colSpan={6} className="text-right py-1.5">
                        {cat} subtotal
                      </td>
                      <td />
                      <td className="text-right font-medium text-foreground-secondary py-1.5">
                        {formatBoqAmount(fromMinorUnits(amt), currency)}
                      </td>
                    </tr>
                  ))}
                  <tr className="font-semibold text-foreground">
                    <td colSpan={6} className="text-right py-2.5">
                      {phase === "all" ? "Direct BOQ subtotal" : "Filtered subtotal"}
                    </td>
                    <td />
                    <td className="text-right py-2.5 font-data text-primary">
                      {formatBoqAmount(fromMinorUnits(filteredSubtotal), currency)}
                    </td>
                  </tr>
                </tfoot>}
              </table>
            </TableScrollRegion>
          </GlassCard>
          <section aria-labelledby="takeoff-heading">
            <h2 id="takeoff-heading" className="mb-2 text-sm font-semibold">Recorded model takeoff</h2>
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              <MetricCard label="Concrete" value={formatEngineeringQty(estimate.concrete_m3, "m³", preferences.units)} icon={Layers} />
              <MetricCard label="Cement" value={estimate.cement_bags.toLocaleString(preferences.units === "imperial" ? "en-US" : "en-IN")} unit="bags" icon={Box} />
              <MetricCard label="Steel & Rebar" value={formatEngineeringQty(totalSteelKg, "kg", preferences.units)} icon={Layers} />
              <MetricCard label="Excavation" value={formatEngineeringQty(estimate.excavation_m3, "m³", preferences.units)} icon={Shovel} />
            </div>
          </section>
        </>
      )}
    </ProjectResultShell>
  );
}
