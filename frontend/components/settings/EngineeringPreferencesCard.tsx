"use client";

import { useState, type KeyboardEvent } from "react";
import { Calculator, Check, CheckCircle2, Cloud, CloudOff, Layers, Loader2, RotateCcw, Sparkles } from "lucide-react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  CODE_STANDARD_META,
  describeGradeDefaults,
  formatArea,
  formatMoney,
  formatVolume,
} from "@/lib/engineering-format";
import { toast } from "@/lib/toast";
import {
  DEFAULT_USER_PREFERENCES,
  useUserPreferences,
  type CodeStandard,
  type ConcreteGrade,
  type ContingencyPct,
  type CurrencyCode,
  type PreferencesSyncState,
  type SteelGrade,
  type UnitSystem,
} from "@/lib/user-preferences";

const UNIT_OPTIONS: { value: UnitSystem; label: string; hint: string }[] = [
  { value: "metric", label: "Metric", hint: "m, m², m³" },
  { value: "imperial", label: "Imperial", hint: "ft, ft², yd³" },
];

const CURRENCY_OPTIONS: { value: CurrencyCode; label: string }[] = [
  { value: "INR", label: "INR (₹)" },
  { value: "USD", label: "USD ($)" },
  { value: "EUR", label: "EUR (€)" },
  { value: "GBP", label: "GBP (£)" },
];

const CODE_OPTIONS: { value: CodeStandard; label: string; region: string }[] = [
  { value: "IS_456", label: "IS 456 / CPWD", region: "India" },
  { value: "ACI_318", label: "ACI 318 / RSMeans", region: "US" },
  { value: "EUROCODE", label: "Eurocode 2", region: "EU" },
];

const CONTINGENCY_OPTIONS: { value: ContingencyPct; label: string; note: string }[] = [
  { value: 5, label: "5%", note: "Tight" },
  { value: 10, label: "10%", note: "Standard" },
  { value: 15, label: "15%", note: "Buffer" },
];

const CONCRETE_GRADES: ConcreteGrade[] = ["M20", "M25", "M30", "M35"];
const STEEL_GRADES: SteelGrade[] = ["Fe415", "Fe500", "Fe550"];

function syncBadge(syncState: PreferencesSyncState) {
  if (syncState === "saving") {
    return {
      icon: Loader2,
      label: "Saving changes…",
      className: "text-sky-700 dark:text-[#7DD3FC]",
      spin: true,
    };
  }
  if (syncState === "synced") {
    return {
      icon: CheckCircle2,
      label: "Synced to your account",
      className: "text-emerald-700 dark:text-[#86EFAC]",
      spin: false,
    };
  }
  if (syncState === "error") {
    return {
      icon: CloudOff,
      label: "Sync failed. Saved locally",
      className: "text-rose-700 dark:text-[#FCA5A5]",
      spin: false,
    };
  }
  return {
    icon: Cloud,
    label: syncState === "local_only" ? "Saved locally (sign in to sync)" : "Loading saved defaults…",
    className: "text-muted-foreground",
    spin: false,
  };
}

function handleRadioKeyDown<T>(
  event: KeyboardEvent<HTMLButtonElement>,
  items: readonly T[],
  index: number,
  onSelect: (value: T) => void,
) {
  if (event.key !== "ArrowRight" && event.key !== "ArrowDown" && event.key !== "ArrowLeft" && event.key !== "ArrowUp") {
    return;
  }
  event.preventDefault();
  const dir = event.key === "ArrowRight" || event.key === "ArrowDown" ? 1 : -1;
  const nextIndex = (index + dir + items.length) % items.length;
  onSelect(items[nextIndex]);
  const group = event.currentTarget.closest("[role='radiogroup']");
  const buttons = group?.querySelectorAll<HTMLButtonElement>("[role='radio']");
  buttons?.[nextIndex]?.focus();
}

export default function EngineeringPreferencesCard() {
  const { preferences, updatePreferences, syncState } = useUserPreferences();
  const [suggestedCode, setSuggestedCode] = useState<CodeStandard | null>(null);

  const apply = <K extends keyof typeof preferences>(key: K, value: (typeof preferences)[K], label: string) => {
    updatePreferences({ [key]: value });
    if (key === "codeStandard") {
      const code = value as CodeStandard;
      const meta = CODE_STANDARD_META[code];
      if (preferences.units !== meta.suggestedUnits || preferences.currency !== meta.suggestedCurrency) {
        setSuggestedCode(code);
      } else {
        setSuggestedCode(null);
      }
    }
    toast(`${label} updated`, { variant: "success" });
  };

  const resetEngineering = () => {
    updatePreferences({
      units: DEFAULT_USER_PREFERENCES.units,
      currency: DEFAULT_USER_PREFERENCES.currency,
      contingencyPct: DEFAULT_USER_PREFERENCES.contingencyPct,
      codeStandard: DEFAULT_USER_PREFERENCES.codeStandard,
      concreteGrade: DEFAULT_USER_PREFERENCES.concreteGrade,
      steelGrade: DEFAULT_USER_PREFERENCES.steelGrade,
    });
    setSuggestedCode(null);
    toast("Engineering defaults restored to Metric / INR / IS 456", { variant: "success" });
  };

  const badge = syncBadge(syncState);
  const SyncIcon = badge.icon;
  const gradeDesc = describeGradeDefaults(
    preferences.codeStandard,
    preferences.concreteGrade,
    preferences.steelGrade,
  );
  const suggestionMeta = suggestedCode ? CODE_STANDARD_META[suggestedCode] : null;
  const showSuggestion =
    suggestionMeta !== null &&
    suggestedCode === preferences.codeStandard &&
    (preferences.units !== suggestionMeta.suggestedUnits ||
      preferences.currency !== suggestionMeta.suggestedCurrency);

  const previewMoneyBaseInr = 12_500_000;
  const previewContingencyInr = previewMoneyBaseInr * (preferences.contingencyPct / 100);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-border bg-white px-4 py-3 dark:bg-[#25272B]">
        <div className="flex flex-wrap items-center gap-2.5">
          <span className={`inline-flex items-center gap-1.5 text-[11px] font-semibold ${badge.className}`}>
            <SyncIcon className={`size-3.5 ${badge.spin ? "animate-spin" : ""}`} aria-hidden="true" />
            {badge.label}
          </span>
          <span className="text-[11px] text-muted-foreground">
            Applied to new projects, planning forms, BOQ previews, and Assistant explanations. Existing saved models stay untouched.
          </span>
        </div>
        <button
          type="button"
          onClick={resetEngineering}
          className="inline-flex shrink-0 items-center gap-1.5 rounded-xl border border-border bg-[#f8fafc] px-3 py-1.5 text-[11px] font-medium text-foreground-secondary transition hover:bg-white hover:text-foreground dark:bg-[#18191C] dark:hover:bg-[#2E3137]"
        >
          <RotateCcw className="size-3.5" aria-hidden="true" />
          Reset engineering defaults
        </button>
      </div>

      {showSuggestion && suggestionMeta && (
        <div
          role="status"
          className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[#0F766E]/30 bg-[#F0FDFA] px-4 py-2.5 text-xs dark:border-white/35 dark:bg-white/8"
        >
          <span className="inline-flex items-center gap-2 text-[#0F172A] dark:text-[#F1F2F4]">
            <Sparkles className="size-4 text-[#0F766E] dark:text-white" aria-hidden="true" />
            <span>
              <strong>{suggestionMeta.label}</strong> typically uses{" "}
              <strong>{suggestionMeta.suggestedUnits === "imperial" ? "Imperial" : "Metric"}</strong> units and{" "}
              <strong>{suggestionMeta.suggestedCurrency}</strong>. Switch those too?
            </span>
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => {
                updatePreferences({
                  units: suggestionMeta.suggestedUnits,
                  currency: suggestionMeta.suggestedCurrency,
                });
                setSuggestedCode(null);
                toast(
                  `Switched to ${suggestionMeta.suggestedUnits === "imperial" ? "Imperial" : "Metric"} & ${suggestionMeta.suggestedCurrency}`,
                  { variant: "success" },
                );
              }}
              className="rounded-lg bg-[#0F766E] px-3 py-1 text-[11px] font-semibold text-white transition hover:bg-[#115E59] dark:bg-white dark:text-[#18191C] dark:hover:bg-[#E5E7EB]"
            >
              Switch to {suggestionMeta.suggestedUnits === "imperial" ? "Imperial" : "Metric"} &amp;{" "}
              {suggestionMeta.suggestedCurrency}
            </button>
            <button
              type="button"
              onClick={() => setSuggestedCode(null)}
              className="rounded-lg px-2 py-1 text-[11px] font-medium text-muted-foreground hover:text-foreground"
            >
              Keep current
            </button>
          </div>
        </div>
      )}

      <div className="grid gap-6 xl:grid-cols-2">
        <Card className="flex h-full flex-col rounded-2xl border-border bg-white shadow-xs dark:bg-[#25272B]">
          <CardHeader className="flex-row items-start gap-3 space-y-0">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-primary/10 text-primary">
              <Calculator className="h-5 w-5" />
            </div>
            <div className="min-w-0 flex-1">
              <CardTitle>Units &amp; BOQ currency</CardTitle>
              <CardDescription>Measurement system, currency formatting, and contingency buffer</CardDescription>
            </div>
          </CardHeader>
          <CardContent className="flex flex-1 flex-col justify-between space-y-5">
            <div className="space-y-5">
              <div>
                <p className="text-xs font-semibold text-foreground-secondary">Measurement units</p>
                <div className="mt-2 grid grid-cols-2 gap-2.5" role="radiogroup" aria-label="Measurement units">
                  {UNIT_OPTIONS.map((opt, idx) => {
                    const active = preferences.units === opt.value;
                    return (
                      <button
                        key={opt.value}
                        type="button"
                        role="radio"
                        aria-checked={active}
                        tabIndex={active ? 0 : -1}
                        onKeyDown={(e) =>
                          handleRadioKeyDown(e, UNIT_OPTIONS.map((o) => o.value), idx, (v) =>
                            apply("units", v, "Measurement units"),
                          )
                        }
                        onClick={() => apply("units", opt.value, "Measurement units")}
                        className={`flex items-center justify-between rounded-xl border px-3.5 py-3 text-left transition ${
                          active
                            ? "border-primary bg-primary/8 text-foreground shadow-xs"
                            : "border-border bg-[#f8fafc] text-foreground-secondary hover:border-[#cbd5e1] hover:bg-white dark:hover:bg-[#2E3137] dark:bg-[#18191C] dark:hover:border-[#4A505A]"
                        }`}
                      >
                        <div>
                          <div className="text-xs font-semibold">{opt.label}</div>
                          <div className="text-[11px] text-muted-foreground">{opt.hint}</div>
                        </div>
                        {active && <Check className="size-3.5 text-primary" />}
                      </button>
                    );
                  })}
                </div>
              </div>

              <div>
                <p className="text-xs font-semibold text-foreground-secondary">Default BOQ currency</p>
                <div className="mt-2 grid grid-cols-4 gap-2" role="radiogroup" aria-label="Default BOQ currency">
                  {CURRENCY_OPTIONS.map((opt, idx) => {
                    const active = preferences.currency === opt.value;
                    return (
                      <button
                        key={opt.value}
                        type="button"
                        role="radio"
                        aria-checked={active}
                        tabIndex={active ? 0 : -1}
                        onKeyDown={(e) =>
                          handleRadioKeyDown(e, CURRENCY_OPTIONS.map((o) => o.value), idx, (v) =>
                            apply("currency", v, "Default currency"),
                          )
                        }
                        onClick={() => apply("currency", opt.value, "Default currency")}
                        className={`rounded-xl border px-2 py-2.5 text-center text-xs font-semibold transition ${
                          active
                            ? "border-primary bg-primary/10 text-primary"
                            : "border-border bg-[#f8fafc] text-foreground-secondary hover:border-[#cbd5e1] hover:bg-white dark:hover:bg-[#2E3137] dark:bg-[#18191C] dark:hover:border-[#4A505A]"
                        }`}
                      >
                        {opt.label}
                      </button>
                    );
                  })}
                </div>
              </div>

              <div>
                <p className="text-xs font-semibold text-foreground-secondary">Default BOQ contingency</p>
                <div className="mt-2 grid grid-cols-3 gap-2" role="radiogroup" aria-label="Default BOQ contingency">
                  {CONTINGENCY_OPTIONS.map((opt, idx) => {
                    const active = preferences.contingencyPct === opt.value;
                    return (
                      <button
                        key={opt.value}
                        type="button"
                        role="radio"
                        aria-checked={active}
                        tabIndex={active ? 0 : -1}
                        onKeyDown={(e) =>
                          handleRadioKeyDown(e, CONTINGENCY_OPTIONS.map((o) => o.value), idx, (v) =>
                            apply("contingencyPct", v, "BOQ contingency"),
                          )
                        }
                        onClick={() => apply("contingencyPct", opt.value, "BOQ contingency")}
                        className={`rounded-xl border px-3 py-2 text-center transition ${
                          active
                            ? "border-primary bg-primary/10 text-primary"
                            : "border-border bg-[#f8fafc] text-foreground-secondary hover:border-[#cbd5e1] hover:bg-white dark:hover:bg-[#2E3137] dark:bg-[#18191C] dark:hover:border-[#4A505A]"
                        }`}
                      >
                        <div className="text-xs font-semibold">{opt.label}</div>
                        <div className="text-[10px] text-muted-foreground">{opt.note}</div>
                      </button>
                    );
                  })}
                </div>
              </div>
            </div>

            <div className="rounded-xl border border-border bg-[#f8fafc] px-3.5 py-2.5 text-[11px] dark:bg-[#18191C]">
              <p className="font-semibold text-foreground-secondary">Live display preview</p>
              <p className="mt-1 font-mono text-[11px] text-muted-foreground">
                {formatVolume(12.5, preferences.units, 2)} · {formatArea(100, preferences.units, 1)} ·{" "}
                {formatMoney(previewMoneyBaseInr, preferences.currency, { convertFrom: "INR" })} (+
                {preferences.contingencyPct}% ={" "}
                {formatMoney(previewContingencyInr, preferences.currency, { convertFrom: "INR" })})
              </p>
            </div>
          </CardContent>
        </Card>

        <Card className="flex h-full flex-col rounded-2xl border-border bg-white shadow-xs dark:bg-[#25272B]">
          <CardHeader className="flex-row items-start gap-3 space-y-0">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-primary/10 text-primary">
              <Layers className="h-5 w-5" />
            </div>
            <div className="min-w-0 flex-1">
              <CardTitle>Design codes &amp; material grades</CardTitle>
              <CardDescription>Default structural assumptions applied to new project models</CardDescription>
            </div>
          </CardHeader>
          <CardContent className="flex flex-1 flex-col justify-between space-y-5">
            <div className="space-y-5">
              <div>
                <p className="text-xs font-semibold text-foreground-secondary">Regional code &amp; rate basis</p>
                <div className="mt-2 grid grid-cols-3 gap-2" role="radiogroup" aria-label="Regional code and rate basis">
                  {CODE_OPTIONS.map((opt, idx) => {
                    const active = preferences.codeStandard === opt.value;
                    return (
                      <button
                        key={opt.value}
                        type="button"
                        role="radio"
                        aria-checked={active}
                        tabIndex={active ? 0 : -1}
                        onKeyDown={(e) =>
                          handleRadioKeyDown(e, CODE_OPTIONS.map((o) => o.value), idx, (v) =>
                            apply("codeStandard", v, "Code standard"),
                          )
                        }
                        onClick={() => apply("codeStandard", opt.value, "Code standard")}
                        className={`flex flex-col items-start rounded-xl border px-3 py-2.5 text-left transition ${
                          active
                            ? "border-primary bg-primary/8 text-foreground shadow-xs"
                            : "border-border bg-[#f8fafc] text-foreground-secondary hover:border-[#cbd5e1] hover:bg-white dark:hover:bg-[#2E3137] dark:bg-[#18191C] dark:hover:border-[#4A505A]"
                        }`}
                      >
                        <div className="flex w-full items-center justify-between gap-1">
                          <span className="text-xs font-semibold">{opt.label}</span>
                          {active && <Check className="size-3.5 shrink-0 text-primary" />}
                        </div>
                        <span className="text-[11px] text-muted-foreground">{opt.region}</span>
                      </button>
                    );
                  })}
                </div>
              </div>

              <div>
                <p className="text-xs font-semibold text-foreground-secondary">Default concrete grade</p>
                <div className="mt-2 grid grid-cols-4 gap-2" role="radiogroup" aria-label="Default concrete grade">
                  {CONCRETE_GRADES.map((grade, idx) => {
                    const active = preferences.concreteGrade === grade;
                    return (
                      <button
                        key={grade}
                        type="button"
                        role="radio"
                        aria-checked={active}
                        tabIndex={active ? 0 : -1}
                        onKeyDown={(e) =>
                          handleRadioKeyDown(e, CONCRETE_GRADES, idx, (v) =>
                            apply("concreteGrade", v, "Concrete grade"),
                          )
                        }
                        onClick={() => apply("concreteGrade", grade, "Concrete grade")}
                        className={`rounded-xl border px-2 py-2.5 text-center font-mono text-xs font-semibold transition ${
                          active
                            ? "border-primary bg-primary/10 text-primary"
                            : "border-border bg-[#f8fafc] text-foreground-secondary hover:border-[#cbd5e1] hover:bg-white dark:hover:bg-[#2E3137] dark:bg-[#18191C] dark:hover:border-[#4A505A]"
                        }`}
                      >
                        {grade}
                      </button>
                    );
                  })}
                </div>
              </div>

              <div>
                <p className="text-xs font-semibold text-foreground-secondary">Default reinforcement steel grade</p>
                <div className="mt-2 grid grid-cols-3 gap-2" role="radiogroup" aria-label="Default steel grade">
                  {STEEL_GRADES.map((grade, idx) => {
                    const active = preferences.steelGrade === grade;
                    return (
                      <button
                        key={grade}
                        type="button"
                        role="radio"
                        aria-checked={active}
                        tabIndex={active ? 0 : -1}
                        onKeyDown={(e) =>
                          handleRadioKeyDown(e, STEEL_GRADES, idx, (v) =>
                            apply("steelGrade", v, "Steel grade"),
                          )
                        }
                        onClick={() => apply("steelGrade", grade, "Steel grade")}
                        className={`rounded-xl border px-2 py-2.5 text-center font-mono text-xs font-semibold transition ${
                          active
                            ? "border-primary bg-primary/10 text-primary"
                            : "border-border bg-[#f8fafc] text-foreground-secondary hover:border-[#cbd5e1] hover:bg-white dark:hover:bg-[#2E3137] dark:bg-[#18191C] dark:hover:border-[#4A505A]"
                        }`}
                      >
                        {grade}
                      </button>
                    );
                  })}
                </div>
              </div>
            </div>

            <div className="rounded-xl border border-border bg-[#f8fafc] px-3.5 py-2.5 text-[11px] dark:bg-[#18191C]">
              <p className="font-semibold text-foreground-secondary">Active code &amp; SI equivalents</p>
              <p className="mt-1 text-muted-foreground">
                {gradeDesc.codeLabel} · {gradeDesc.concreteLabel} · {gradeDesc.steelLabel}
              </p>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
