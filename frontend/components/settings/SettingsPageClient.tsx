"use client";

import { useState } from "react";
import Link from "next/link";
import {
  ArrowLeft,
  ArrowUpRight,
  BarChart3,
  Calculator,
  CheckCircle2,
  Download,
  HelpCircle,
  Layers,
  Lock,
  Monitor,
  RotateCcw,
  ShieldAlert,
  Trash2,
  User,
  Wrench,
  X,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import AuthStatusCard from "@/components/settings/AuthStatusCard";
import BillingPlanCard from "@/components/settings/BillingPlanCard";
import EngineeringPreferencesCard from "@/components/settings/EngineeringPreferencesCard";
import ViewportPreferencesCard from "@/components/settings/ViewportPreferencesCard";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { toast } from "@/lib/toast";
import { useAuthUser } from "@/lib/useAuthUser";
import {
  DEFAULT_USER_PREFERENCES,
  readBillingProfile,
  useUserPreferences,
} from "@/lib/user-preferences";

type SectionId = "billing" | "engineering" | "viewport" | "account" | "data";

type NavItem = {
  id: SectionId;
  label: string;
  description: string;
  icon: LucideIcon;
};

const NAV_ITEMS: NavItem[] = [
  {
    id: "billing",
    label: "Subscription & Quotas",
    description: "Manage your active plan, daily AI and export limits, and tax invoices.",
    icon: BarChart3,
  },
  {
    id: "engineering",
    label: "Engineering Defaults",
    description: "Configure default measurement units, BOQ currency, design codes, and material grades.",
    icon: Calculator,
  },
  {
    id: "viewport",
    label: "3D Viewport & AI",
    description: "Tune 3D terrain graphics quality, map overlays, and StruvoCivil Assistant behavior.",
    icon: Monitor,
  },
  {
    id: "account",
    label: "Account & Firm",
    description: "Update your organization name, GSTIN / tax details, and active session.",
    icon: User,
  },
  {
    id: "data",
    label: "Data & Privacy",
    description: "Export your workspace preferences, reset defaults, or manage account deletion.",
    icon: ShieldAlert,
  },
];

type ResourceLink = {
  href: string;
  icon: LucideIcon;
  title: string;
  admin?: boolean;
};

const RESOURCES: ResourceLink[] = [
  { href: "/help", icon: HelpCircle, title: "Help & Guide" },
];

const ADMIN_RESOURCES: ResourceLink[] = [
  { href: "/admin/rates", icon: Wrench, title: "Rate Library", admin: true },
  { href: "/admin/templates", icon: Layers, title: "Project Templates", admin: true },
];

export default function SettingsPageClient() {
  const { user, isAdmin, loading } = useAuthUser();
  const { preferences, updatePreferences } = useUserPreferences();
  const [activeTab, setActiveTab] = useState<SectionId>("billing");
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [deleteConfirm, setDeleteConfirm] = useState("");

  const links = !loading && isAdmin ? [...RESOURCES, ...ADMIN_RESOURCES] : RESOURCES;

  const exportPreferences = () => {
    const payload = {
      exported_at: new Date().toISOString(),
      preferences,
      billing_profile: readBillingProfile(),
    };
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "struvocivil-settings.json";
    a.click();
    URL.revokeObjectURL(url);
    toast("Settings exported as JSON", { variant: "success" });
  };

  const resetDefaults = () => {
    updatePreferences(DEFAULT_USER_PREFERENCES);
    toast("Workspace preferences reset to defaults", { variant: "success" });
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-hidden bg-[#f8fafc] text-foreground">
      <header className="flex shrink-0 flex-wrap items-center justify-between gap-4 border-b border-border bg-white px-6 py-3.5 lg:px-8">
        <div className="flex items-center gap-3">
          <Link
            href="/dashboard"
            className="inline-flex items-center gap-1.5 rounded-xl border border-border bg-white px-3 py-1.5 text-xs font-semibold text-foreground-secondary transition hover:border-[#cbd5e1] hover:text-foreground"
          >
            <ArrowLeft className="size-3.5" />
            Dashboard
          </Link>
          <span className="text-xs text-muted-foreground">/</span>
          <h1 className="text-base font-semibold tracking-tight text-foreground">Workspace Settings</h1>
        </div>
      </header>

      <div className="flex min-h-0 flex-1 flex-col overflow-hidden lg:flex-row">
        <aside className="shrink-0 border-b border-border bg-white px-4 py-3 lg:flex lg:h-full lg:w-64 lg:flex-col lg:justify-between lg:overflow-y-auto lg:border-r lg:border-b-0 lg:px-4 lg:py-5">
          <nav aria-label="Settings sections" className="flex gap-1.5 overflow-x-auto lg:flex-col lg:gap-1">
            <p className="hidden px-3 pb-1.5 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground lg:block">
              Preferences
            </p>
            {NAV_ITEMS.map(({ id, label, icon: Icon }) => {
              const active = activeTab === id;
              return (
                <button
                  key={id}
                  type="button"
                  aria-current={active ? "page" : undefined}
                  onClick={() => setActiveTab(id)}
                  className={`flex shrink-0 items-center gap-2.5 rounded-xl px-3 py-2.5 text-left text-xs font-medium transition ${
                    active
                      ? "bg-primary/10 font-semibold text-primary"
                      : "text-foreground-secondary hover:bg-muted/70 hover:text-foreground"
                  }`}
                >
                  <Icon className="size-4 shrink-0" />
                  <span>{label}</span>
                </button>
              );
            })}
          </nav>

          <div className="hidden border-t border-border pt-4 lg:block">
            <p className="px-3 pb-2 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
              Resources
            </p>
            <div className="space-y-1">
              {links.map(({ href, icon: Icon, title, admin }) => (
                <Link
                  key={href}
                  href={href}
                  className="flex items-center justify-between rounded-xl px-3 py-2 text-xs font-medium text-foreground-secondary transition hover:bg-muted/70 hover:text-foreground"
                >
                  <span className="flex items-center gap-2.5">
                    <Icon className="size-4 shrink-0 text-muted-foreground" />
                    <span>{title}</span>
                  </span>
                  {admin ? <Badge variant="primary">Admin</Badge> : <ArrowUpRight className="size-3.5 text-muted-foreground" />}
                </Link>
              ))}
            </div>
          </div>
        </aside>

        <main className="min-h-0 min-w-0 flex-1 overflow-y-auto px-6 py-6 pb-20 lg:px-10">
          {activeTab === "billing" && <BillingPlanCard />}

          {activeTab === "engineering" && <EngineeringPreferencesCard />}

          {activeTab === "viewport" && <ViewportPreferencesCard />}

          {activeTab === "account" && (
            <div className="grid items-stretch gap-6 xl:grid-cols-2">
              <AuthStatusCard />
              <Card className="flex h-full flex-col justify-between rounded-2xl border-border bg-white shadow-xs">
                <CardHeader className="flex-row items-start gap-3 space-y-0">
                  <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-primary/10 text-primary">
                    <Lock className="h-5 w-5" />
                  </div>
                  <div className="min-w-0 flex-1">
                    <CardTitle>Session &amp; security</CardTitle>
                    <CardDescription>Authentication status and workspace access controls</CardDescription>
                  </div>
                </CardHeader>
                <CardContent className="space-y-4">
                  <div className="rounded-xl border border-border bg-[#f8fafc] p-4">
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-semibold text-foreground">Authentication state</span>
                      <span className="inline-flex items-center gap-1.5 text-xs font-medium text-emerald-700">
                        <CheckCircle2 className="size-3.5" />
                        {user ? "Active session" : "Guest / Local"}
                      </span>
                    </div>
                    <p className="mt-1.5 text-xs text-muted-foreground">
                      {user
                        ? `Signed in as ${user.email} (${user.role}). Your saved projects and folders are scoped to this account.`
                        : "Sign in to sync your saved projects, folders, and subscription quotas across devices."}
                    </p>
                  </div>
                  <div className="rounded-xl border border-border bg-[#f8fafc] p-4">
                    <p className="text-xs font-semibold text-foreground">Workspace isolation</p>
                    <p className="mt-1 text-xs text-muted-foreground">
                      All site boundaries, 3D models, and BOQ estimates remain private to your account unless explicitly exported.
                    </p>
                  </div>
                </CardContent>
              </Card>
            </div>
          )}

          {activeTab === "data" && (
            <div className="space-y-6">
              <div className="grid gap-6 xl:grid-cols-2">
                <Card className="rounded-2xl border-border bg-white shadow-xs">
                  <CardHeader className="flex-row items-start gap-3 space-y-0">
                    <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-primary/10 text-primary">
                      <Download className="h-5 w-5" />
                    </div>
                    <div>
                      <CardTitle>Backup &amp; portability</CardTitle>
                      <CardDescription>Download your preferences or restore default engineering settings</CardDescription>
                    </div>
                  </CardHeader>
                  <CardContent className="grid gap-3 sm:grid-cols-2">
                    <button
                      type="button"
                      onClick={exportPreferences}
                      className="flex items-center gap-3 rounded-xl border border-border bg-[#f8fafc] p-4 text-left transition hover:border-[#cbd5e1] hover:bg-white"
                    >
                      <Download className="size-4 shrink-0 text-primary" />
                      <div>
                        <p className="text-xs font-semibold text-foreground">Export settings</p>
                        <p className="text-[11px] text-muted-foreground">Download JSON snapshot</p>
                      </div>
                    </button>

                    <button
                      type="button"
                      onClick={resetDefaults}
                      className="flex items-center gap-3 rounded-xl border border-border bg-[#f8fafc] p-4 text-left transition hover:border-[#cbd5e1] hover:bg-white"
                    >
                      <RotateCcw className="size-4 shrink-0 text-foreground-secondary" />
                      <div>
                        <p className="text-xs font-semibold text-foreground">Reset preferences</p>
                        <p className="text-[11px] text-muted-foreground">Restore Metric &amp; Auto</p>
                      </div>
                    </button>
                  </CardContent>
                </Card>

                <Card className="rounded-2xl border-border bg-white shadow-xs">
                  <CardHeader className="flex-row items-start gap-3 space-y-0">
                    <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-primary/10 text-primary">
                      <ShieldAlert className="h-5 w-5" />
                    </div>
                    <div>
                      <CardTitle>Data retention &amp; privacy</CardTitle>
                      <CardDescription>How StruvoCivil handles project geometry, AI prompts, and billing records</CardDescription>
                    </div>
                  </CardHeader>
                  <CardContent className="space-y-2.5 text-xs leading-relaxed text-foreground-secondary">
                    <p>• Saved projects, site polygons, and BOQ sheets belong strictly to your workspace.</p>
                    <p>• Deleting your account removes personal profile data and projects while preserving anonymized tax invoices as required by law.</p>
                  </CardContent>
                </Card>
              </div>

              <Card className="rounded-2xl border-destructive/30 bg-white shadow-xs">
                <CardContent className="flex flex-wrap items-center justify-between gap-4 p-6">
                  <div>
                    <h3 className="text-sm font-semibold text-destructive">Danger zone · Delete account</h3>
                    <p className="mt-1 text-xs text-muted-foreground">
                      Permanently remove your account, cancel active subscriptions, and erase saved workspace projects.
                    </p>
                  </div>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => {
                      setDeleteConfirm("");
                      setDeleteOpen(true);
                    }}
                    className="h-9 rounded-xl border-destructive/35 px-4 text-xs font-semibold text-destructive hover:bg-destructive/10"
                  >
                    <Trash2 className="mr-1.5 size-3.5" />
                    Delete account
                  </Button>
                </CardContent>
              </Card>
            </div>
          )}
        </main>
      </div>

      {deleteOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-6 backdrop-blur-xs"
          role="dialog"
          aria-modal="true"
          aria-labelledby="delete-account-title"
        >
          <div className="w-full max-w-md rounded-2xl border border-border bg-white p-6 shadow-xl">
            <div className="flex items-start justify-between gap-4">
              <div>
                <h2 id="delete-account-title" className="text-base font-semibold text-destructive">
                  Delete account
                </h2>
                <p className="mt-1 text-xs leading-relaxed text-muted-foreground">
                  This action permanently deletes your saved projects and cancels active subscriptions. Type{" "}
                  <strong className="font-mono text-foreground">DELETE</strong> to confirm.
                </p>
              </div>
              <button
                type="button"
                aria-label="Close delete confirmation"
                onClick={() => setDeleteOpen(false)}
                className="rounded-lg p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground"
              >
                <X className="size-4" />
              </button>
            </div>
            <input
              type="text"
              value={deleteConfirm}
              onChange={(e) => setDeleteConfirm(e.target.value)}
              placeholder="Type DELETE"
              aria-label="Type DELETE to confirm"
              className="mt-4 h-10 w-full rounded-xl border border-border bg-[#f8fafc] px-3 font-mono text-xs text-foreground outline-none focus:border-destructive focus:bg-white"
            />
            <div className="mt-5 flex justify-end gap-2">
              <Button type="button" variant="outline" size="sm" onClick={() => setDeleteOpen(false)}>
                Cancel
              </Button>
              <Button
                type="button"
                variant="destructive"
                size="sm"
                disabled={deleteConfirm !== "DELETE"}
                onClick={() => {
                  setDeleteOpen(false);
                  toast("Self-serve account deletion will be enabled alongside Phase 2 billing.");
                }}
              >
                Confirm deletion
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
