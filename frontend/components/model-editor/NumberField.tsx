"use client";
import { useState } from "react";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";
export function NumberField({ label, caption = label, value, onChange, onPendingChange, onLiveChange, step = 0.1, positive = false, min, hideLabel = false, disabled = false, inputClassName, preservePrecision = false }: { label: string; caption?: string; value: number; onChange: (value: number) => void; onPendingChange?: (pending: boolean) => void; onLiveChange?: (value: number | null) => void; step?: number; positive?: boolean; min?: number; hideLabel?: boolean; disabled?: boolean; inputClassName?: string; preservePrecision?: boolean }) {
  const displayValue = (v:number) => preservePrecision ? String(v) : Number(v.toFixed(6)).toString();
  const [draft, setDraft] = useState(displayValue(value));
  const [touched,setTouched]=useState(false);
  const [error, setError] = useState<string | null>(null);
  const confirm = () => {
    if(!touched)return;
    const next = Number(draft);
    if (!draft.trim() || !Number.isFinite(next) || positive && next <= 0 || min !== undefined && next < min) { setError(positive ? "Enter a value greater than zero." : min !== undefined ? `Enter a finite number of at least ${min}.` : "Enter a finite number."); onLiveChange?.(null); return; }
    setError(null);
    setTouched(false);
    onLiveChange?.(null);
    if (next !== value) onChange(next);
    onPendingChange?.(false);
  };
  return <label className="space-y-1 text-[10px] text-muted-foreground"><span className={hideLabel ? "sr-only" : undefined}>{caption}</span><Input aria-label={label} aria-invalid={!!error} disabled={disabled} className={cn("h-8 px-2 font-data text-xs focus-visible:border-primary focus-visible:ring-1 focus-visible:ring-primary/25", inputClassName)} type="text" inputMode="decimal" data-step={step} value={touched ? draft : displayValue(value)} onChange={event => {
    const raw = event.target.value;
    setTouched(true);
    setDraft(raw);
    const trimmed = raw.trim();
    const parsed = Number(trimmed);
    const completeNumber = trimmed !== "" && !/[.eE+-]$/.test(trimmed) && Number.isFinite(parsed) && (!positive || parsed > 0) && (min === undefined || parsed >= min);
    onLiveChange?.(completeNumber ? parsed : null);
    onPendingChange?.(true);
  }} onBlur={confirm} onKeyDown={event => { if (event.key === "Enter") event.currentTarget.blur(); if (event.key === "Escape") { setDraft(displayValue(value)); setTouched(false); setError(null); onLiveChange?.(null); onPendingChange?.(false); event.stopPropagation(); } }} />{error && <span role="alert" className="block text-destructive">{error}</span>}</label>;
}

