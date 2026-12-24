"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { AlertCircle, CheckCircle2, History, RotateCcw, ShieldCheck, X } from "lucide-react";
import type { MemoryView } from "@/lib/generated/stage1";
import { useProjectStore } from "@/stores/projectStore";

export interface ProjectMemoryDrawerProps {
  projectId: number | null;
  open?: boolean;
  onClose?: () => void;
  onMemoryChanged?: () => void;
}

function formatConstraint(item: MemoryView): string {
  const c = item.content;
  if (c.kind === "REQUIREMENT") {
    const val = Array.isArray(c.constraint.value)
      ? c.constraint.value.join(", ")
      : String(c.constraint.value);
    const unit = c.constraint.unit ? ` ${c.constraint.unit}` : "";
    return `${c.key} ${c.constraint.operator} ${val}${unit}`;
  }
  if (c.kind === "PREFERENCE") {
    return `${c.key}: ${c.value}`;
  }
  if (c.kind === "DECISION") {
    return c.statement;
  }
  return c.statement;
}

export default function ProjectMemoryDrawer({
  projectId,
  open = true,
  onClose,
  onMemoryChanged,
}: ProjectMemoryDrawerProps) {
  const items = useProjectStore((s) => s.items);
  const loading = useProjectStore((s) => s.loading);
  const error = useProjectStore((s) => s.error);
  const fetchProjectMemory = useProjectStore((s) => s.fetchProjectMemory);
  const submitRetractMemory = useProjectStore((s) => s.submitRetractMemory);
  const submitConfirmAssumption = useProjectStore((s) => s.submitConfirmAssumption);

  const [confirmingItemId, setConfirmingItemId] = useState<string | null>(null);
  const [confirmValue, setConfirmValue] = useState<string>("");
  const [confirmUnit, setConfirmUnit] = useState<string>("");
  const [busyId, setBusyId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const reqCounterRef = useRef(0);

  useEffect(() => {
    if (!open || !projectId) return;
    void fetchProjectMemory(projectId);
  }, [open, projectId, fetchProjectMemory]);

  const { activeAssumptions, confirmedItems, historyItems } = useMemo(() => {
    const assumptions: MemoryView[] = [];
    const confirmed: MemoryView[] = [];
    const history: MemoryView[] = [];
    for (const item of items) {
      if (item.status === "RETRACTED" || item.status === "SUPERSEDED" || item.status === "REJECTED") {
        history.push(item);
      } else if (item.content.kind === "ASSUMPTION" && (item.status === "PROPOSED" || item.status === "ACCEPTED")) {
        assumptions.push(item);
      } else if (item.status === "ACCEPTED") {
        confirmed.push(item);
      }
    }
    return { activeAssumptions: assumptions, confirmedItems: confirmed, historyItems: history };
  }, [items]);

  if (!open) return null;

  const parseConfirmedValue = (raw: string): string | number | boolean => {
    const trimmed = raw.trim();
    if (trimmed.toLowerCase() === "true") return true;
    if (trimmed.toLowerCase() === "false") return false;
    const asNum = Number(trimmed);
    if (trimmed !== "" && Number.isFinite(asNum)) return asNum;
    return trimmed;
  };

  const handleConfirmSubmit = async (item: MemoryView) => {
    if (!projectId) return;
    const trimmed = confirmValue.trim();
    if (!trimmed) {
      setActionError("Enter the confirmed actual value before saving.");
      return;
    }
    setBusyId(item.versionId);
    setActionError(null);
    try {
      reqCounterRef.current += 1;
      const clientRequestId =
        typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
          ? crypto.randomUUID()
          : `confirm-${item.id}-${item.version}-${reqCounterRef.current}`;
      await submitConfirmAssumption(projectId, {
        assumptionItemId: item.id,
        assumptionVersion: item.version,
        confirmedValue: parseConfirmedValue(trimmed),
        unit: confirmUnit.trim() || null,
        clientRequestId,
      });
      setConfirmingItemId(null);
      setConfirmValue("");
      setConfirmUnit("");
      onMemoryChanged?.();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Could not confirm assumption.");
    } finally {
      setBusyId(null);
    }
  };

  const handleRetract = async (item: MemoryView) => {
    if (!projectId) return;
    setBusyId(item.versionId);
    setActionError(null);
    try {
      await submitRetractMemory(projectId, item.id, item.version, item.status);
      onMemoryChanged?.();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Could not retract memory item.");
    } finally {
      setBusyId(null);
    }
  };

  return (
    <section
      data-testid="project-memory-drawer"
      aria-label="Project Memory"
      className="flex max-h-[420px] flex-col overflow-hidden rounded-xl border border-[#E2E8F0] bg-white text-xs text-[#0F172A] shadow-sm dark:border-[#383C44] dark:bg-[#25272B] dark:text-[#F1F2F4]"
    >
      <header className="flex items-center justify-between gap-2 border-b border-[#E2E8F0] bg-[#F8FAFC] px-3 py-2 dark:border-[#383C44] dark:bg-[#18191C]">
        <div className="flex items-center gap-1.5 font-semibold">
          <ShieldCheck className="size-3.5 text-[#0F766E] dark:text-[#75D4C5]" aria-hidden="true" />
          <span>Project Memory</span>
          <span className="rounded-full bg-[#0F766E]/10 px-1.5 py-0.5 text-[10px] font-semibold text-[#0F766E] dark:bg-[#1D4140] dark:text-[#75D4C5]">
            {confirmedItems.length} confirmed
          </span>
        </div>
        {onClose && (
          <button
            type="button"
            aria-label="Close Project Memory"
            onClick={onClose}
            className="cursor-pointer rounded p-1 text-[#475569] hover:bg-slate-200/60 hover:text-[#0F172A] dark:text-[#B8C0CC] dark:hover:bg-[#2E3137] dark:hover:text-[#F1F2F4]"
          >
            <X className="size-3.5" />
          </button>
        )}
      </header>

      <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-3">
        {(error || actionError) && (
          <p
            role="alert"
            className="rounded-lg border border-rose-200 bg-rose-50 px-2.5 py-1.5 text-[11px] text-rose-700 dark:border-[#F87171]/40 dark:bg-[#381F22] dark:text-[#FCA5A5]"
          >
            {actionError || error}
          </p>
        )}

        {loading && items.length === 0 && (
          <p className="text-[11px] text-[#475569] dark:text-[#B8C0CC]">Loading project memory…</p>
        )}

        {!loading && items.length === 0 && (
          <p className="text-[11px] text-[#475569] dark:text-[#B8C0CC]">
            No saved project requirements or assumptions yet. Confirmed inputs stay scoped to this project only.
          </p>
        )}

        {/* Active ASSUMED Items needing confirmation */}
        {activeAssumptions.length > 0 && (
          <div className="space-y-1.5">
            <h3 className="flex items-center gap-1 text-[11px] font-semibold uppercase tracking-wide text-amber-700 dark:text-[#FCD581]">
              <AlertCircle className="size-3" aria-hidden="true" />
              <span>Assumed Inputs ({activeAssumptions.length})</span>
            </h3>
            <ul className="space-y-2">
              {activeAssumptions.map((item) => {
                const assumption = item.content.kind === "ASSUMPTION" ? item.content : null;
                const isEditing = confirmingItemId === item.id;
                const isBusy = busyId === item.versionId;
                return (
                  <li
                    key={item.versionId}
                    data-testid={`memory-assumption-${item.id}`}
                    className="space-y-1.5 rounded-lg border border-amber-200 bg-amber-50/70 p-2.5 dark:border-[#F5B94A]/40 dark:bg-[#18191C]"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0 space-y-0.5">
                        <div className="flex items-center gap-1.5">
                          <span className="rounded bg-amber-200/80 px-1.5 py-0.5 text-[9.5px] font-bold uppercase text-amber-900 dark:bg-[#332714] dark:text-[#FCD581]">
                            ASSUMED
                          </span>
                          <span className="font-medium text-[#0F172A] dark:text-[#F1F2F4]">
                            {assumption?.statement}
                          </span>
                        </div>
                        {assumption?.rationale && (
                          <p className="text-[10.5px] text-[#475569] dark:text-[#B8C0CC]">
                            Rationale: {assumption.rationale}
                          </p>
                        )}
                        {assumption?.confirmationRequirement && (
                          <p className="text-[10.5px] text-[#475569] dark:text-[#B8C0CC]">
                            Needs: {assumption.confirmationRequirement}
                          </p>
                        )}
                      </div>
                      {!isEditing && (
                        <button
                          type="button"
                          disabled={isBusy || !projectId}
                          onClick={() => {
                            setConfirmingItemId(item.id);
                            setConfirmValue("");
                            setConfirmUnit("");
                            setActionError(null);
                          }}
                          className="shrink-0 cursor-pointer rounded-md bg-[#0F766E] px-2 py-1 text-[10.5px] font-semibold text-white transition hover:bg-[#115E59] disabled:opacity-50"
                        >
                          Confirm actual value
                        </button>
                      )}
                    </div>

                    {isEditing && (
                      <div className="flex flex-wrap items-center gap-1.5 border-t border-amber-200/80 pt-2 dark:border-[#383C44]">
                        <input
                          type="text"
                          aria-label={`Confirmed value for ${assumption?.statement ?? item.id}`}
                          placeholder="Actual value (e.g. 220)"
                          value={confirmValue}
                          onChange={(e) => setConfirmValue(e.target.value)}
                          className="h-7 min-w-[120px] flex-1 rounded border border-[#CBD5E1] bg-white px-2 text-[11px] text-[#0F172A] outline-none focus:border-[#0F766E] dark:border-[#383C44] dark:bg-[#25272B] dark:text-[#F1F2F4] dark:focus:border-[#75D4C5]"
                        />
                        <input
                          type="text"
                          aria-label={`Unit for ${assumption?.statement ?? item.id}`}
                          placeholder="Unit (e.g. kPa, m)"
                          value={confirmUnit}
                          onChange={(e) => setConfirmUnit(e.target.value)}
                          className="h-7 w-24 rounded border border-[#CBD5E1] bg-white px-2 text-[11px] text-[#0F172A] outline-none focus:border-[#0F766E] dark:border-[#383C44] dark:bg-[#25272B] dark:text-[#F1F2F4] dark:focus:border-[#75D4C5]"
                        />
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => void handleConfirmSubmit(item)}
                          className="h-7 cursor-pointer rounded bg-[#0F766E] px-2.5 text-[11px] font-semibold text-white hover:bg-[#115E59] disabled:opacity-50"
                        >
                          {isBusy ? "Saving…" : "Save"}
                        </button>
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => setConfirmingItemId(null)}
                          className="h-7 cursor-pointer rounded border border-[#CBD5E1] px-2 text-[11px] text-[#475569] hover:bg-slate-100 dark:border-[#383C44] dark:text-[#B8C0CC] dark:hover:bg-[#2E3137]"
                        >
                          Cancel
                        </button>
                      </div>
                    )}
                  </li>
                );
              })}
            </ul>
          </div>
        )}

        {/* Confirmed Requirements / Decisions / Preferences */}
        {confirmedItems.length > 0 && (
          <div className="space-y-1.5">
            <h3 className="flex items-center gap-1 text-[11px] font-semibold uppercase tracking-wide text-emerald-700 dark:text-[#75D4C5]">
              <CheckCircle2 className="size-3" aria-hidden="true" />
              <span>Confirmed Requirements &amp; Decisions ({confirmedItems.length})</span>
            </h3>
            <ul className="space-y-1.5">
              {confirmedItems.map((item) => {
                const isBusy = busyId === item.versionId;
                const reqSource = item.content.kind === "REQUIREMENT" ? item.content.source : null;
                return (
                  <li
                    key={item.versionId}
                    data-testid={`memory-confirmed-${item.id}`}
                    className="flex items-start justify-between gap-2 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-2 dark:border-[#383C44] dark:bg-[#18191C]"
                  >
                    <div className="min-w-0 space-y-0.5">
                      <p className="font-medium text-[#0F172A] dark:text-[#F1F2F4]">
                        {formatConstraint(item)}
                      </p>
                      <div className="flex flex-wrap items-center gap-1.5 text-[10px] text-[#475569] dark:text-[#B8C0CC]">
                        <span className="rounded bg-emerald-500/15 px-1.5 py-0.5 font-semibold text-emerald-700 dark:bg-[#1D4140] dark:text-[#75D4C5]">
                          {item.content.kind}
                        </span>
                        {reqSource && <span>Source: {reqSource}</span>}
                        <span>v{item.version}</span>
                      </div>
                    </div>
                    <button
                      type="button"
                      disabled={isBusy || !projectId}
                      aria-label={`Retract ${formatConstraint(item)}`}
                      onClick={() => void handleRetract(item)}
                      className="inline-flex shrink-0 cursor-pointer items-center gap-1 rounded border border-[#E2E8F0] bg-white px-2 py-1 text-[10.5px] font-medium text-[#475569] hover:border-rose-300 hover:text-rose-700 disabled:opacity-50 dark:border-[#383C44] dark:bg-[#25272B] dark:text-[#B8C0CC] dark:hover:text-[#FCA5A5]"
                    >
                      <RotateCcw className="size-3" aria-hidden="true" />
                      <span>Retract</span>
                    </button>
                  </li>
                );
              })}
            </ul>
          </div>
        )}

        {/* Retracted / Superseded History */}
        {historyItems.length > 0 && (
          <details className="rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-2 dark:border-[#383C44] dark:bg-[#18191C]">
            <summary className="flex cursor-pointer items-center gap-1.5 text-[11px] font-semibold text-[#475569] dark:text-[#B8C0CC]">
              <History className="size-3" aria-hidden="true" />
              <span>Retracted &amp; Superseded History ({historyItems.length})</span>
            </summary>
            <ul className="mt-2 space-y-1.5">
              {historyItems.map((item) => (
                <li
                  key={item.versionId}
                  data-testid={`memory-history-${item.id}`}
                  className="flex items-center justify-between gap-2 rounded border border-[#E2E8F0]/80 bg-white px-2 py-1.5 text-[10.5px] opacity-80 dark:border-[#383C44] dark:bg-[#25272B]"
                >
                  <span className="truncate line-through text-[#475569] dark:text-[#B8C0CC]">
                    {formatConstraint(item)}
                  </span>
                  <span className="shrink-0 rounded bg-slate-200 px-1.5 py-0.5 text-[9.5px] font-semibold text-slate-700 dark:bg-[#2E3137] dark:text-[#B8C0CC]">
                    {item.status}
                  </span>
                </li>
              ))}
            </ul>
          </details>
        )}
      </div>
    </section>
  );
}
