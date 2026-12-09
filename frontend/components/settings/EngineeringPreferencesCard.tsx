"use client";

import { Calculator, Check, Layers } from "lucide-react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { toast } from "@/lib/toast";
import {
  useUserPreferences,
  type CodeStandard,
  type ConcreteGrade,
  type ContingencyPct,
  type CurrencyCode,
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

export default function EngineeringPreferencesCard() {
  const { preferences, updatePreferences } = useUserPreferences();

  const apply = <K extends keyof typeof preferences>(key: K, value: (typeof preferences)[K], label: string) => {
    updatePreferences({ [key]: value });
    toast(`${label} updated`, { variant: "success" });
  };

  return (
    <div className="grid gap-6 xl:grid-cols-2">
      <Card className="h-full rounded-2xl border-border bg-white shadow-xs">
        <CardHeader className="flex-row items-start gap-3 space-y-0">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-primary/10 text-primary">
            <Calculator className="h-5 w-5" />
          </div>
          <div className="min-w-0 flex-1">
            <CardTitle>Units &amp; BOQ currency</CardTitle>
            <CardDescription>Measurement system, currency formatting, and contingency buffer</CardDescription>
          </div>
        </CardHeader>
        <CardContent className="space-y-5">
          <div>
            <p className="text-xs font-semibold text-foreground-secondary">Measurement units</p>
            <div className="mt-2 grid grid-cols-2 gap-2.5" role="radiogroup" aria-label="Measurement units">
              {UNIT_OPTIONS.map((opt) => {
                const active = preferences.units === opt.value;
                return (
                  <button
                    key={opt.value}
                    type="button"
                    role="radio"
                    aria-checked={active}
                    onClick={() => apply("units", opt.value, "Measurement units")}
                    className={`flex items-center justify-between rounded-xl border px-3.5 py-3 text-left transition ${
                      active
                        ? "border-primary bg-primary/8 text-foreground shadow-xs"
                        : "border-border bg-[#f8fafc] text-foreground-secondary hover:border-[#cbd5e1] hover:bg-white"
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
              {CURRENCY_OPTIONS.map((opt) => {
                const active = preferences.currency === opt.value;
                return (
                  <button
                    key={opt.value}
                    type="button"
                    role="radio"
                    aria-checked={active}
                    onClick={() => apply("currency", opt.value, "Default currency")}
                    className={`rounded-xl border px-2 py-2.5 text-center text-xs font-semibold transition ${
                      active
                        ? "border-primary bg-primary/10 text-primary"
                        : "border-border bg-[#f8fafc] text-foreground-secondary hover:border-[#cbd5e1] hover:bg-white"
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
              {CONTINGENCY_OPTIONS.map((opt) => {
                const active = preferences.contingencyPct === opt.value;
                return (
                  <button
                    key={opt.value}
                    type="button"
                    role="radio"
                    aria-checked={active}
                    onClick={() => apply("contingencyPct", opt.value, "BOQ contingency")}
                    className={`rounded-xl border px-3 py-2 text-center transition ${
                      active
                        ? "border-primary bg-primary/10 text-primary"
                        : "border-border bg-[#f8fafc] text-foreground-secondary hover:border-[#cbd5e1] hover:bg-white"
                    }`}
                  >
                    <div className="text-xs font-semibold">{opt.label}</div>
                    <div className="text-[10px] text-muted-foreground">{opt.note}</div>
                  </button>
                );
              })}
            </div>
          </div>
        </CardContent>
      </Card>

      <Card className="h-full rounded-2xl border-border bg-white shadow-xs">
        <CardHeader className="flex-row items-start gap-3 space-y-0">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-primary/10 text-primary">
            <Layers className="h-5 w-5" />
          </div>
          <div className="min-w-0 flex-1">
            <CardTitle>Design codes &amp; material grades</CardTitle>
            <CardDescription>Default structural assumptions applied to new project models</CardDescription>
          </div>
        </CardHeader>
        <CardContent className="space-y-5">
          <div>
            <p className="text-xs font-semibold text-foreground-secondary">Regional code &amp; rate basis</p>
            <div className="mt-2 grid grid-cols-3 gap-2" role="radiogroup" aria-label="Regional code and rate basis">
              {CODE_OPTIONS.map((opt) => {
                const active = preferences.codeStandard === opt.value;
                return (
                  <button
                    key={opt.value}
                    type="button"
                    role="radio"
                    aria-checked={active}
                    onClick={() => apply("codeStandard", opt.value, "Code standard")}
                    className={`flex flex-col items-start rounded-xl border px-3 py-2.5 text-left transition ${
                      active
                        ? "border-primary bg-primary/8 text-foreground shadow-xs"
                        : "border-border bg-[#f8fafc] text-foreground-secondary hover:border-[#cbd5e1] hover:bg-white"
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
              {CONCRETE_GRADES.map((grade) => {
                const active = preferences.concreteGrade === grade;
                return (
                  <button
                    key={grade}
                    type="button"
                    role="radio"
                    aria-checked={active}
                    onClick={() => apply("concreteGrade", grade, "Concrete grade")}
                    className={`rounded-xl border px-2 py-2.5 text-center font-mono text-xs font-semibold transition ${
                      active
                        ? "border-primary bg-primary/10 text-primary"
                        : "border-border bg-[#f8fafc] text-foreground-secondary hover:border-[#cbd5e1] hover:bg-white"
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
              {STEEL_GRADES.map((grade) => {
                const active = preferences.steelGrade === grade;
                return (
                  <button
                    key={grade}
                    type="button"
                    role="radio"
                    aria-checked={active}
                    onClick={() => apply("steelGrade", grade, "Steel grade")}
                    className={`rounded-xl border px-2 py-2.5 text-center font-mono text-xs font-semibold transition ${
                      active
                        ? "border-primary bg-primary/10 text-primary"
                        : "border-border bg-[#f8fafc] text-foreground-secondary hover:border-[#cbd5e1] hover:bg-white"
                    }`}
                  >
                    {grade}
                  </button>
                );
              })}
            </div>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
