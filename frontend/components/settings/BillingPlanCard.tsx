"use client";

import { useEffect, useState } from "react";
import { BarChart3, Building2, Check, CreditCard, Receipt, Sparkles, X } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api } from "@/lib/api";
import { toast } from "@/lib/toast";
import type { UsageMetric, UsageSummary } from "@/lib/types";

function UsageTile({ label, metric }: { label: string; metric: UsageMetric }) {
  const unlimited = metric.unlimited || metric.max == null || metric.max === 0;
  const current = metric.current ?? 0;
  const max = metric.max ?? 0;
  const ratio = unlimited ? 0 : max === 0 ? 1 : current / max;
  const pct = unlimited ? 100 : Math.min(100, Math.round(ratio * 100));
  const tone = unlimited ? "bg-primary/40 dark:bg-white/75" : ratio >= 1 ? "bg-destructive" : ratio >= 0.8 ? "bg-amber-500" : "bg-primary dark:bg-white";
  const value = unlimited ? "Unlimited" : `${current.toLocaleString()} / ${max.toLocaleString()}`;
  const over = !unlimited && current > max;

  return (
    <div className="rounded-xl border border-border bg-[#f8fafc] p-4 dark:bg-[#18191C]">
      <div className="flex items-baseline justify-between gap-2">
        <span className="text-xs font-medium text-foreground-secondary">{label}</span>
        <span className={`font-mono text-xs font-semibold ${over ? "text-destructive" : "text-foreground"}`}>{value}</span>
      </div>
      <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-muted dark:bg-[#2E3137]">
        <div className={`h-full rounded-full transition-all ${tone}`} style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}

const PLAN_TIERS = [
  {
    id: "free",
    name: "Starter (Free)",
    price: "₹0",
    sub: "Forever free for evaluation",
    features: [
      "Up to 3 active projects",
      "10 3D generations per day",
      "5 AI architectural plans per day",
      "10 CAD / PDF exports per day",
    ],
  },
  {
    id: "pro",
    name: "StruvoCivil Pro",
    price: "₹999 / mo",
    sub: "or $19 / mo USD · Billed monthly",
    highlighted: true,
    features: [
      "Up to 25 active projects",
      "100 3D generations & 50 AI plans / day",
      "100 DXF, GLB, SVG & PDF exports / day",
      "GST / VAT tax invoices & priority queue",
    ],
  },
  {
    id: "team",
    name: "Engineering Team",
    price: "Custom",
    sub: "Multi-seat firms & custom rate libraries",
    features: [
      "Unlimited projects & shared folders",
      "Shared firm rate library & templates",
      "Centralized billing & GST invoicing",
      "Dedicated onboarding & SLA support",
    ],
  },
];

export default function BillingPlanCard() {
  const [summary, setSummary] = useState<UsageSummary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [upgradeOpen, setUpgradeOpen] = useState(false);

  useEffect(() => {
    api
      .get<UsageSummary>("/api/usage/summary")
      .then(setSummary)
      .catch((e: Error) => setError(e.message));
  }, []);

  const plan = summary?.plan ?? "free";
  const isFree = plan === "free";

  return (
    <div className="space-y-6">
      <Card className="rounded-2xl border-border bg-white shadow-xs dark:bg-[#25272B]">
        <CardHeader className="flex-row flex-wrap items-center justify-between gap-4 space-y-0 border-b border-border pb-5">
          <div className="flex items-start gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-primary/10 text-primary">
              <BarChart3 className="h-5 w-5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <CardTitle>Subscription &amp; usage quotas</CardTitle>
                {summary && (
                  <Badge variant="primary" className="capitalize">
                    {summary.plan}
                  </Badge>
                )}
              </div>
              <CardDescription className="mt-0.5">
                Live project capacity, daily AI planning allowances, and billing status
              </CardDescription>
            </div>
          </div>

          {summary && (
            <Button
              type="button"
              size="sm"
              variant={isFree ? "default" : "outline"}
              onClick={() => setUpgradeOpen(true)}
              className="h-9 rounded-xl px-4 text-xs font-semibold"
            >
              {isFree ? (
                <>
                  <Sparkles className="mr-1.5 size-3.5" />
                  Upgrade to Pro
                </>
              ) : (
                <>
                  <CreditCard className="mr-1.5 size-3.5" />
                  Manage subscription
                </>
              )}
            </Button>
          )}
        </CardHeader>

        <CardContent className="pt-5">
          {error && <p className="text-sm text-destructive">{error}</p>}
          {!summary && !error && <p className="text-sm text-muted-foreground">Loading usage…</p>}
          {summary && (
            <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
              <UsageTile label="Projects" metric={summary.projects} />
              <UsageTile label="Generations today" metric={summary.generations_today} />
              <UsageTile label="AI plans today" metric={summary.llm_plans_today} />
              <UsageTile label="Exports today" metric={summary.exports_today} />
            </div>
          )}
        </CardContent>
      </Card>

      <div className="grid gap-5 lg:grid-cols-3">
        {PLAN_TIERS.map((tier) => {
          const isCurrent = plan === tier.id;
          return (
            <Card
              key={tier.id}
              className={`flex flex-col justify-between rounded-2xl bg-card shadow-xs ${
                tier.highlighted ? "border-primary/40 ring-1 ring-primary/15" : "border-border"
              }`}
            >
              <CardHeader className="pb-3">
                <div className="flex items-center justify-between gap-2">
                  <CardTitle className="text-base">{tier.name}</CardTitle>
                  {isCurrent && <Badge variant="primary">Current</Badge>}
                  {!isCurrent && tier.highlighted && <Badge variant="outline">Recommended</Badge>}
                </div>
                <div className="mt-2">
                  <span className="text-2xl font-bold tracking-tight text-foreground">{tier.price}</span>
                  <p className="mt-0.5 text-xs text-muted-foreground">{tier.sub}</p>
                </div>
              </CardHeader>
              <CardContent className="flex flex-1 flex-col justify-between gap-5 pt-2">
                <ul className="space-y-2.5">
                  {tier.features.map((feat) => (
                    <li key={feat} className="flex items-start gap-2 text-xs text-foreground-secondary">
                      <Check className="mt-0.5 size-3.5 shrink-0 text-primary" />
                      <span>{feat}</span>
                    </li>
                  ))}
                </ul>
                <Button
                  type="button"
                  variant={tier.highlighted && !isCurrent ? "default" : "outline"}
                  size="sm"
                  disabled={isCurrent}
                  onClick={() => {
                    if (tier.id === "team") {
                      toast("Team plans can be requested via support once billing is live.");
                    } else {
                      setUpgradeOpen(true);
                    }
                  }}
                  className="w-full rounded-xl text-xs font-semibold"
                >
                  {isCurrent ? "Active plan" : tier.id === "team" ? "Contact sales" : "Select Pro"}
                </Button>
              </CardContent>
            </Card>
          );
        })}
      </div>

      <Card className="rounded-2xl border-border bg-white shadow-xs dark:bg-[#25272B]">
        <CardHeader className="flex-row items-center justify-between gap-4 space-y-0 border-b border-border pb-4">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-muted text-foreground-secondary">
              <Receipt className="size-4" />
            </div>
            <div>
              <CardTitle className="text-sm">Billing history &amp; tax invoices</CardTitle>
              <CardDescription className="text-xs">
                Download GST / VAT compliant PDF receipts for past payments
              </CardDescription>
            </div>
          </div>
          <Building2 className="hidden size-4 text-muted-foreground sm:block" />
        </CardHeader>
        <CardContent className="py-6 text-center text-xs text-muted-foreground">
          {isFree
            ? "No invoices yet. Upgrade to StruvoCivil Pro to generate monthly GST / VAT tax invoices."
            : "No completed invoices recorded yet. Receipts will appear here after your next billing cycle."}
        </CardContent>
      </Card>

      {upgradeOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-6 backdrop-blur-xs"
          role="dialog"
          aria-modal="true"
          aria-labelledby="plan-upgrade-title"
        >
          <div className="w-full max-w-lg rounded-2xl border border-border bg-white p-6 shadow-xl dark:bg-[#25272B]">
            <div className="flex items-start justify-between gap-4">
              <div>
                <span className="inline-flex items-center gap-1.5 text-[11px] font-semibold text-primary">
                  <Sparkles className="size-3" />
                  StruvoCivil Pro
                </span>
                <h2 id="plan-upgrade-title" className="mt-2 text-lg font-semibold text-foreground">
                  {isFree ? "Upgrade your workspace" : "Subscription & billing"}
                </h2>
                <p className="mt-1 text-xs text-muted-foreground">
                  Designed for active civil engineers, architects, and planning teams.
                </p>
              </div>
              <button
                type="button"
                aria-label="Close plan modal"
                onClick={() => setUpgradeOpen(false)}
                className="rounded-lg p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground"
              >
                <X className="size-4" />
              </button>
            </div>

            <div className="mt-5 rounded-xl border border-primary/25 bg-[#f0fdfa]/60 p-4 dark:border-white/40 dark:bg-white/12">
              <div className="flex items-baseline justify-between">
                <div>
                  <p className="text-sm font-semibold text-foreground">Pro Plan</p>
                  <p className="text-xs text-muted-foreground">Billed monthly · Cancel anytime</p>
                </div>
                <div className="text-right">
                  <span className="text-xl font-bold text-foreground">₹999</span>
                  <span className="text-xs text-muted-foreground"> / mo</span>
                  <p className="text-[11px] text-muted-foreground">or $19 / mo USD</p>
                </div>
              </div>
              <ul className="mt-4 space-y-2">
                {PLAN_TIERS[1].features.map((item) => (
                  <li key={item} className="flex items-start gap-2 text-xs text-foreground-secondary">
                    <Check className="mt-0.5 size-3.5 shrink-0 text-primary" />
                    <span>{item}</span>
                  </li>
                ))}
              </ul>
            </div>

            <div className="mt-5 flex items-center justify-end gap-2">
              <Button type="button" variant="outline" size="sm" onClick={() => setUpgradeOpen(false)}>
                Close
              </Button>
              <Button
                type="button"
                size="sm"
                onClick={() => {
                  setUpgradeOpen(false);
                  toast("Self-serve checkout activates once payment gateway keys are configured.");
                }}
              >
                {isFree ? "Continue to checkout" : "Open billing portal"}
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
