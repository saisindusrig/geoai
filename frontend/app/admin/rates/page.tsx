"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import {
  ArrowDown,
  ArrowLeft,
  ArrowUp,
  ArrowUpDown,
  Check,
  ChevronDown,
  Download,
  Globe,
  Layers,
  Pencil,
  Plus,
  RefreshCw,
  RotateCcw,
  Search,
  Trash2,
  X,
} from "lucide-react";
import BrandLogo from "@/components/brand/BrandLogo";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ContentSkeleton, InlineSpinner } from "@/components/ui/loading-feedback";
import { TableScrollRegion } from "@/components/ui/table-scroll-region";
import { api } from "@/lib/api";
import {
  formatMoney,
  fxDisclosureText,
  normalizeCurrency,
} from "@/lib/engineering-format";
import { toast, toastPromise } from "@/lib/toast";
import type { RateItem } from "@/lib/types";
import { useAuthUser } from "@/lib/useAuthUser";
import { useUserPreferences, type CurrencyCode } from "@/lib/user-preferences";

type RateCategory =
  | "concrete"
  | "steel"
  | "earthwork"
  | "pipeline"
  | "formwork"
  | "other";

type SortKey = "item_code" | "item_name" | "category" | "unit" | "rate" | "updated_at";
type SortDir = "asc" | "desc";

type RateDraft = {
  region: string;
  item_code: string;
  item_name: string;
  unit: string;
  rate: string;
  currency: CurrencyCode;
  scope: "default" | "custom";
};

const UNIT_PRESETS = ["m3", "sqm", "m", "kg", "bag", "nos", "ls", "tonne", "hr", "day"];
const CURRENCY_OPTIONS: CurrencyCode[] = ["INR", "USD", "EUR", "GBP"];
const REGION_PRESETS = ["default", "IN", "US", "EU", "UK"];

const CATEGORY_META: Record<
  RateCategory,
  { label: string; short: string; textClass: string }
> = {
  concrete: {
    label: "Concrete & Cement",
    short: "Concrete",
    textClass: "text-sky-700 dark:text-[#7DD3FC]",
  },
  steel: {
    label: "Steel & Rebar",
    short: "Steel",
    textClass: "text-indigo-700 dark:text-[#A5B4FC]",
  },
  earthwork: {
    label: "Earthwork & Road",
    short: "Earthwork & Road",
    textClass: "text-amber-700 dark:text-[#FCD581]",
  },
  pipeline: {
    label: "Pipes & Drainage",
    short: "Pipes & Drainage",
    textClass: "text-teal-700 dark:text-white",
  },
  formwork: {
    label: "Formwork & Safety",
    short: "Formwork & Safety",
    textClass: "text-emerald-700 dark:text-[#86EFAC]",
  },
  other: {
    label: "General / Other",
    short: "Other",
    textClass: "text-[#475569] dark:text-[#B8C0CC]",
  },
};

function inferCategory(item: Pick<RateItem, "item_code" | "item_name">): RateCategory {
  const hay = `${item.item_code} ${item.item_name}`.toLowerCase();
  if (/(conc|cement|mortar|grout|rcc\s*(slab|beam|col|foot)|pcc)/.test(hay)) return "concrete";
  if (/(steel|rebar|fe\d|tmt|strand|bolt|weld|truss)/.test(hay)) return "steel";
  if (/(excav|backfill|earth|soil|sand|bedding|asphalt|bitum|road|wmm|sub-base|subgrade|granul|gravel)/.test(hay)) {
    return "earthwork";
  }
  if (/(pipe|hdpe|pvc|drain|sewer|manhole|culvert|valve)/.test(hay)) return "pipeline";
  if (/(formwork|shutter|scaffold|barrier|parapet|railing|safety|guard)/.test(hay)) return "formwork";
  return "other";
}

function formatUpdatedDate(iso?: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleDateString(undefined, { day: "2-digit", month: "short", year: "numeric" });
}

function csvCell(value: string | number | null | undefined): string {
  const str = String(value ?? "");
  if (/[",\n\r]/.test(str)) return `"${str.replace(/"/g, '""')}"`;
  return str;
}

function emptyDraft(region: string, currency: CurrencyCode, scope: "default" | "custom"): RateDraft {
  return {
    region,
    item_code: "",
    item_name: "",
    unit: "m3",
    rate: "",
    currency,
    scope,
  };
}

export default function RatesPage() {
  const { isAdmin } = useAuthUser();
  const { preferences } = useUserPreferences();

  const [region, setRegion] = useState("default");
  const [loading, setLoading] = useState(true);
  const [rates, setRates] = useState<RateItem[]>([]);
  const [error, setError] = useState("");
  const loadPending = useRef(false);

  const [query, setQuery] = useState("");
  const [categoryFilter, setCategoryFilter] = useState<"all" | RateCategory>("all");
  const [sortKey, setSortKey] = useState<SortKey>("item_code");
  const [sortDir, setSortDir] = useState<SortDir>("asc");

  // Inline numeric rate edits tracked by row ID
  const [inlineDrafts, setInlineDrafts] = useState<Record<number, string>>({});
  const [savingIds, setSavingIds] = useState<Set<number>>(new Set());

  // Modals: add/edit & delete/reset confirmation
  const [modalMode, setModalMode] = useState<"add" | "edit" | null>(null);
  const [editingItem, setEditingItem] = useState<RateItem | null>(null);
  const [formDraft, setFormDraft] = useState<RateDraft>(() =>
    emptyDraft("default", preferences.currency, "custom"),
  );
  const [formError, setFormError] = useState("");
  const [formBusy, setFormBusy] = useState(false);

  const [deleteTarget, setDeleteTarget] = useState<RateItem | null>(null);
  const [deleteBusy, setDeleteBusy] = useState(false);

  const load = useCallback(async (targetRegion: string) => {
    if (loadPending.current) return;
    loadPending.current = true;
    setLoading(true);
    try {
      const qs = targetRegion ? `?region=${encodeURIComponent(targetRegion)}` : "";
      const list = await api.get<RateItem[]>(`/api/admin/rates${qs}`);
      setRates(list);
      setInlineDrafts({});
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load rates.");
    } finally {
      loadPending.current = false;
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => void load(region), 0);
    return () => window.clearTimeout(timer);
  }, [load, region]);

  useEffect(() => {
    if (!modalMode && !deleteTarget) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !formBusy && !deleteBusy) {
        setModalMode(null);
        setEditingItem(null);
        setDeleteTarget(null);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [modalMode, deleteTarget, formBusy, deleteBusy]);

  const enrichedRates = useMemo(
    () => rates.map((item) => ({ ...item, category: inferCategory(item) })),
    [rates],
  );

  const categoryCounts = useMemo(() => {
    const counts = new Map<RateCategory, number>();
    for (const r of enrichedRates) {
      counts.set(r.category, (counts.get(r.category) ?? 0) + 1);
    }
    return counts;
  }, [enrichedRates]);

  const customCount = useMemo(
    () => rates.filter((r) => Boolean(r.is_custom)).length,
    [rates],
  );

  const visibleRates = useMemo(() => {
    const q = query.trim().toLowerCase();
    const filtered = enrichedRates.filter((item) => {
      if (categoryFilter !== "all" && item.category !== categoryFilter) return false;
      if (!q) return true;
      return (
        item.item_code.toLowerCase().includes(q) ||
        item.item_name.toLowerCase().includes(q) ||
        item.unit.toLowerCase().includes(q) ||
        item.currency.toLowerCase().includes(q) ||
        CATEGORY_META[item.category].label.toLowerCase().includes(q)
      );
    });

    const mult = sortDir === "asc" ? 1 : -1;
    return [...filtered].sort((a, b) => {
      if (sortKey === "rate") return (a.rate - b.rate) * mult;
      if (sortKey === "updated_at") {
        const ta = a.updated_at ? Date.parse(a.updated_at) : 0;
        const tb = b.updated_at ? Date.parse(b.updated_at) : 0;
        return (ta - tb) * mult;
      }
      const sa = sortKey === "category" ? CATEGORY_META[a.category].label : String(a[sortKey] ?? "");
      const sb = sortKey === "category" ? CATEGORY_META[b.category].label : String(b[sortKey] ?? "");
      return sa.localeCompare(sb) * mult;
    });
  }, [enrichedRates, query, categoryFilter, sortKey, sortDir]);

  const primaryStoredCurrency = useMemo<CurrencyCode>(() => {
    const first = rates[0]?.currency;
    return normalizeCurrency(first || "INR");
  }, [rates]);

  const mixedCurrencies = useMemo(() => {
    return new Set(rates.map((r) => normalizeCurrency(r.currency))).size > 1;
  }, [rates]);

  const lastUpdatedIso = useMemo(() => {
    let best = 0;
    let bestIso: string | null = null;
    for (const r of rates) {
      if (!r.updated_at) continue;
      const ms = Date.parse(r.updated_at);
      if (!Number.isNaN(ms) && ms > best) {
        best = ms;
        bestIso = r.updated_at;
      }
    }
    return bestIso;
  }, [rates]);

  const fxBanner =
    rates.length > 0 && !mixedCurrencies
      ? fxDisclosureText(primaryStoredCurrency, preferences.currency)
      : null;

  const toggleSort = (nextKey: SortKey) => {
    if (sortKey === nextKey) {
      setSortDir((prev) => (prev === "asc" ? "desc" : "asc"));
    } else {
      setSortKey(nextKey);
      setSortDir(nextKey === "rate" || nextKey === "updated_at" ? "desc" : "asc");
    }
  };

  const renderSortIcon = (key: SortKey) => {
    if (sortKey !== key) return <ArrowUpDown className="size-3 opacity-45" aria-hidden="true" />;
    return sortDir === "asc" ? (
      <ArrowUp className="size-3 text-primary" aria-hidden="true" />
    ) : (
      <ArrowDown className="size-3 text-primary" aria-hidden="true" />
    );
  };

  const openAddModal = () => {
    setEditingItem(null);
    setFormDraft(
      emptyDraft(
        region,
        mixedCurrencies ? preferences.currency : primaryStoredCurrency,
        isAdmin ? "default" : "custom",
      ),
    );
    setFormError("");
    setModalMode("add");
  };

  const openEditModal = (item: RateItem) => {
    setEditingItem(item);
    setFormDraft({
      region: item.region || region,
      item_code: item.item_code,
      item_name: item.item_name,
      unit: item.unit,
      rate: String(item.rate),
      currency: normalizeCurrency(item.currency),
      scope: item.is_custom ? "custom" : "default",
    });
    setFormError("");
    setModalMode("edit");
  };

  const saveInlineRate = async (item: RateItem) => {
    const raw = inlineDrafts[item.id];
    if (raw === undefined) return;
    const parsed = Number(raw);
    if (!Number.isFinite(parsed) || parsed < 0) {
      toast("Enter a valid non-negative number", { variant: "error" });
      return;
    }
    if (parsed === item.rate) {
      setInlineDrafts((prev) => {
        const next = { ...prev };
        delete next[item.id];
        return next;
      });
      return;
    }
    setSavingIds((prev) => new Set(prev).add(item.id));
    try {
      const updated = await toastPromise(
        api.put<RateItem>(`/api/admin/rates/${item.id}`, {
          region: item.region,
          item_code: item.item_code,
          item_name: item.item_name,
          unit: item.unit,
          rate: parsed,
          currency: item.currency,
        }),
        {
          loading: "Saving rate…",
          success: isAdmin
            ? `${item.item_code} updated`
            : `${item.item_code} saved as your custom rate`,
        },
      );
      setRates((prev) => prev.map((r) => (r.id === item.id ? updated : r)));
      setInlineDrafts((prev) => {
        const next = { ...prev };
        delete next[item.id];
        return next;
      });
    } catch {
      // Keep draft so user can fix or retry
    } finally {
      setSavingIds((prev) => {
        const next = new Set(prev);
        next.delete(item.id);
        return next;
      });
    }
  };

  const revertInlineRate = (id: number) => {
    setInlineDrafts((prev) => {
      const next = { ...prev };
      delete next[id];
      return next;
    });
  };

  const submitForm = async (event: React.FormEvent) => {
    event.preventDefault();
    const code = formDraft.item_code.trim().toUpperCase();
    const name = formDraft.item_name.trim();
    const unit = formDraft.unit.trim();
    const parsedRate = Number(formDraft.rate);
    const targetRegion = formDraft.region.trim() || "default";

    if (!code) {
      setFormError("Item code is required (e.g. CONC-M25).");
      return;
    }
    if (!name) {
      setFormError("Item name is required.");
      return;
    }
    if (!unit) {
      setFormError("Unit is required (e.g. m3, sqm, kg).");
      return;
    }
    if (formDraft.rate.trim() === "" || !Number.isFinite(parsedRate) || parsedRate < 0) {
      setFormError("Rate must be a finite, non-negative number.");
      return;
    }

    setFormBusy(true);
    setFormError("");
    const payload = {
      region: targetRegion,
      item_code: code,
      item_name: name,
      unit,
      rate: parsedRate,
      currency: formDraft.currency,
      scope: isAdmin ? formDraft.scope : "custom",
    };

    try {
      if (modalMode === "edit" && editingItem) {
        await toastPromise(api.put<RateItem>(`/api/admin/rates/${editingItem.id}`, payload), {
          loading: "Saving changes…",
          success: isAdmin ? `${code} saved` : `${code} saved to your custom rates`,
        });
      } else {
        await toastPromise(api.post<RateItem>("/api/admin/rates", payload), {
          loading: "Adding rate…",
          success: `${code} added`,
        });
      }
      setModalMode(null);
      setEditingItem(null);
      if (targetRegion !== region) {
        setRegion(targetRegion);
      } else {
        await load(region);
      }
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Could not save rate item.");
    } finally {
      setFormBusy(false);
    }
  };

  const confirmDelete = async () => {
    if (!deleteTarget || deleteBusy) return;
    setDeleteBusy(true);
    try {
      const label = deleteTarget.is_custom && !isAdmin ? "Resetting to default…" : "Removing rate…";
      const done = deleteTarget.is_custom && !isAdmin
        ? `${deleteTarget.item_code} reset to default`
        : `${deleteTarget.item_code} removed`;
      await toastPromise(api.delete(`/api/admin/rates/${deleteTarget.id}`), {
        loading: label,
        success: done,
      });
      setDeleteTarget(null);
      await load(region);
    } catch {
      // toastPromise already surfaced the error
    } finally {
      setDeleteBusy(false);
    }
  };

  const exportCsv = () => {
    const header = ["item_code", "item_name", "category", "scope", "unit", "rate", "currency", "region", "updated_at"];
    const rows = visibleRates.map((r) =>
      [
        r.item_code,
        r.item_name,
        CATEGORY_META[r.category].label,
        r.is_custom ? "custom" : "default",
        r.unit,
        r.rate,
        r.currency,
        r.region,
        r.updated_at ?? "",
      ]
        .map(csvCell)
        .join(","),
    );
    const csv = [header.join(","), ...rows].join("\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `struvocivil-rates-${region}.csv`;
    a.click();
    URL.revokeObjectURL(url);
    toast(`Exported ${visibleRates.length} rates as CSV`, { variant: "success" });
  };

  const activeCategoryTabs: Array<{ id: "all" | RateCategory; label: string; count: number }> = [
    { id: "all", label: "All", count: enrichedRates.length },
    ...(Object.keys(CATEGORY_META) as RateCategory[])
      .filter((key) => (categoryCounts.get(key) ?? 0) > 0)
      .map((key) => ({
        id: key,
        label: CATEGORY_META[key].short,
        count: categoryCounts.get(key) ?? 0,
      })),
  ];

  const dirtyCount = Object.keys(inlineDrafts).length;

  return (
    <div className="flex min-h-0 w-full flex-1 flex-col overflow-hidden bg-[#f8fafc] text-foreground dark:bg-[#18191C]">
      {/* Full-width single header matching /settings */}
      <header className="flex shrink-0 flex-wrap items-center justify-between gap-3 border-b border-border bg-white px-5 py-3.5 lg:px-8 dark:bg-[#25272B]">
        <div className="flex min-w-0 items-center gap-3">
          <Link
            href="/dashboard"
            aria-label="StruvoCivil home"
            title="Dashboard"
            className="grid size-8 shrink-0 place-items-center rounded-lg transition hover:bg-muted"
          >
            <BrandLogo variant="icon" className="w-7" decorative />
          </Link>
          <Link
            href="/settings"
            className="inline-flex shrink-0 items-center gap-1.5 rounded-xl border border-border bg-white px-3 py-1.5 text-xs font-semibold text-foreground-secondary transition hover:border-[#cbd5e1] hover:text-foreground dark:bg-[#25272B] dark:hover:border-[#4A505A]"
          >
            <ArrowLeft className="size-3.5" aria-hidden="true" />
            Settings
          </Link>
          <span className="text-xs text-muted-foreground">/</span>
          <h1 className="truncate text-base font-semibold tracking-tight text-foreground">
            Material &amp; Labor Rates
          </h1>
          <span className="hidden text-[11px] font-medium text-muted-foreground sm:inline">
            {isAdmin ? "Global + Custom" : "Your Rate Library"}
          </span>
        </div>

        <div className="flex w-full flex-wrap items-center gap-2 lg:w-auto lg:flex-nowrap">
          {/* Single bordered input — avoids double border from global unlayered input CSS */}
          <div className="relative min-w-[200px] flex-1 lg:w-72 lg:flex-initial">
            <Search
              className="pointer-events-none absolute left-3 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground"
              aria-hidden="true"
            />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search code, item, or unit…"
              aria-label="Search rates"
              className="h-9 w-full rounded-xl border border-border bg-[#f8fafc] pl-9 pr-8 text-xs text-foreground placeholder:text-muted-foreground dark:bg-[#18191C] dark:text-[#F1F2F4]"
            />
            {query && (
              <button
                type="button"
                aria-label="Clear search"
                onClick={() => setQuery("")}
                className="absolute right-2 top-1/2 grid size-5 -translate-y-1/2 place-items-center rounded-md text-muted-foreground hover:bg-muted hover:text-foreground"
              >
                <X className="size-3" aria-hidden="true" />
              </button>
            )}
          </div>

          {/* Single bordered select — avoids nested border from global unlayered select CSS */}
          <div className="relative shrink-0">
            <Globe
              className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground"
              aria-hidden="true"
            />
            <select
              aria-label="Rate region"
              value={region}
              onChange={(e) => setRegion(e.target.value)}
              className="h-9 appearance-none rounded-xl border border-border bg-[#f8fafc] pl-8 pr-8 text-xs font-medium text-foreground dark:bg-[#18191C] dark:text-[#F1F2F4]"
            >
              {REGION_PRESETS.map((reg) => (
                <option key={reg} value={reg}>
                  {reg === "default" ? "Default region" : reg}
                </option>
              ))}
            </select>
            <ChevronDown
              className="pointer-events-none absolute right-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground"
              aria-hidden="true"
            />
          </div>

          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => void load(region)}
            disabled={loading}
            aria-label="Refresh rates"
            className="h-9 shrink-0 rounded-xl px-2.5"
          >
            <RefreshCw className={`size-3.5 ${loading ? "animate-spin" : ""}`} aria-hidden="true" />
          </Button>

          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={exportCsv}
            disabled={visibleRates.length === 0}
            className="h-9 shrink-0 gap-1.5 rounded-xl px-3 text-xs"
          >
            <Download className="size-3.5" aria-hidden="true" />
            Export CSV
          </Button>

          <Button
            type="button"
            size="sm"
            onClick={openAddModal}
            className="h-9 shrink-0 gap-1.5 rounded-xl bg-[#0F766E] px-3.5 text-xs font-semibold text-white hover:bg-[#115E59] dark:bg-white dark:text-[#18191C] dark:hover:bg-[#E5E7EB]"
          >
            <Plus className="size-3.5" aria-hidden="true" />
            Add rate
          </Button>
        </div>
      </header>

      <main className="min-h-0 w-full flex-1 overflow-y-auto px-5 py-5 pb-16 lg:px-8">
        <div className="w-full space-y-5">
          {/* Full-width KPI summary strip with balanced fixed heights */}
          <div className="grid grid-cols-2 gap-3.5 xl:grid-cols-4">
            <div className="flex min-h-[82px] flex-col justify-between rounded-2xl border border-border bg-white px-4 py-3.5 dark:bg-[#25272B]">
              <p className="text-[11px] font-medium text-muted-foreground">Active rate items</p>
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-mono text-2xl font-semibold leading-none text-foreground">
                  {rates.length}
                </span>
                {customCount > 0 && (
                  <span className="whitespace-nowrap text-[11px] font-semibold text-[#0F766E] dark:text-white">
                    {customCount} custom
                  </span>
                )}
                {visibleRates.length !== rates.length && (
                  <span className="whitespace-nowrap text-[11px] font-medium text-primary">
                    {visibleRates.length} shown
                  </span>
                )}
              </div>
            </div>

            <div className="flex min-h-[82px] flex-col justify-between rounded-2xl border border-border bg-white px-4 py-3.5 dark:bg-[#25272B]">
              <p className="text-[11px] font-medium text-muted-foreground">Categories</p>
              <div className="flex items-center gap-2">
                <Layers className="size-4 shrink-0 text-primary" aria-hidden="true" />
                <span className="font-mono text-2xl font-semibold leading-none text-foreground">
                  {categoryCounts.size}
                </span>
                <span className="truncate text-[11px] text-muted-foreground">
                  trade groups
                </span>
              </div>
            </div>

            <div className="flex min-h-[82px] flex-col justify-between rounded-2xl border border-border bg-white px-4 py-3.5 dark:bg-[#25272B]">
              <p className="text-[11px] font-medium text-muted-foreground">Stored currency</p>
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono text-2xl font-semibold leading-none text-foreground">
                  {rates.length === 0 ? "—" : mixedCurrencies ? "Mixed" : primaryStoredCurrency}
                </span>
                {rates.length > 0 && !mixedCurrencies && preferences.currency !== primaryStoredCurrency ? (
                  <Link
                    href="/settings?tab=engineering"
                    title={fxBanner ?? undefined}
                    className="whitespace-nowrap text-[11px] font-semibold text-[#0F766E] hover:underline dark:text-white"
                  >
                    Preview: {preferences.currency}
                  </Link>
                ) : (
                  <Link
                    href="/settings?tab=engineering"
                    className="whitespace-nowrap text-[11px] text-muted-foreground hover:text-primary hover:underline"
                  >
                    Defaults ↗
                  </Link>
                )}
              </div>
            </div>

            <div className="flex min-h-[82px] flex-col justify-between rounded-2xl border border-border bg-white px-4 py-3.5 dark:bg-[#25272B]">
              <p className="text-[11px] font-medium text-muted-foreground">Last updated</p>
              <p className="font-mono text-lg font-semibold leading-none text-foreground">
                {formatUpdatedDate(lastUpdatedIso)}
              </p>
            </div>
          </div>

          {/* Info strip & FX disclosure */}
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
            <p>
              {isAdmin
                ? "Edit rates inline (Enter / ✓ to save, Esc to revert). Global defaults apply across all workspaces; personal overrides stay private to your account."
                : "Edit any rate inline (Enter / ✓ to save, Esc to revert) to save your own personal override. Standard defaults stay untouched and can be restored anytime."}
            </p>
            {fxBanner && (
              <span className="whitespace-nowrap text-[11px] font-medium text-[#0F766E] dark:text-white">
                {fxBanner}
              </span>
            )}
          </div>

          {dirtyCount > 0 && (
            <div
              role="status"
              className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2 text-xs text-amber-800 dark:border-[#F5B94A]/35 dark:bg-[#332714] dark:text-[#FCD581]"
            >
              <span>
                {dirtyCount} unsaved inline {dirtyCount === 1 ? "edit" : "edits"}. Press Enter or click the checkmark to save.
              </span>
              <button
                type="button"
                onClick={() => setInlineDrafts({})}
                className="font-semibold underline underline-offset-2 hover:opacity-80"
              >
                Discard all
              </button>
            </div>
          )}

          {/* Category Filter Pills */}
          {!loading && rates.length > 0 && (
            <div className="flex flex-wrap items-center gap-2" role="tablist" aria-label="Filter rates by category">
              {activeCategoryTabs.map((tab) => {
                const active = categoryFilter === tab.id;
                return (
                  <button
                    key={tab.id}
                    type="button"
                    role="tab"
                    aria-selected={active}
                    onClick={() => setCategoryFilter(tab.id)}
                    className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-medium transition ${
                      active
                        ? "border-primary bg-primary/10 font-semibold text-primary"
                        : "border-border bg-white text-foreground-secondary hover:border-[#cbd5e1] hover:text-foreground dark:bg-[#25272B] dark:hover:border-[#4A505A]"
                    }`}
                  >
                    <span>{tab.label}</span>
                    <span className={`font-mono text-[10.5px] ${active ? "text-primary" : "text-muted-foreground"}`}>
                      {tab.count}
                    </span>
                  </button>
                );
              })}
            </div>
          )}

          {error && (
            <div
              role="alert"
              className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-destructive/30 bg-rose-50 px-4 py-3 text-sm text-destructive dark:bg-[#381F22] dark:text-[#FCA5A5]"
            >
              <span>{error}</span>
              <Button variant="outline" size="sm" disabled={loading} onClick={() => void load(region)}>
                Retry
              </Button>
            </div>
          )}

          {loading ? (
            <Card className="rounded-2xl border-border bg-white p-6 dark:bg-[#25272B]">
              <ContentSkeleton label="Loading rates…" layout="rows" />
            </Card>
          ) : error && rates.length === 0 ? null : (
            <Card className="w-full overflow-hidden rounded-2xl border-border bg-white shadow-xs dark:bg-[#25272B]">
              <TableScrollRegion label="Material and labor rates table">
                <table className="w-full min-w-[820px] border-collapse text-sm">
                  <thead className="sticky top-0 z-10 border-b border-border bg-[#f8fafc] dark:bg-[#1E2024]">
                    <tr>
                      {(
                        [
                          { key: "item_code", label: "Code", align: "left" },
                          { key: "item_name", label: "Item", align: "left" },
                          { key: "category", label: "Category", align: "left" },
                          { key: "unit", label: "Unit", align: "left" },
                          { key: "rate", label: "Rate / unit", align: "right" },
                          { key: "updated_at", label: "Updated", align: "left" },
                        ] as const
                      ).map((col) => (
                        <th
                          key={col.key}
                          aria-sort={
                            sortKey === col.key
                              ? sortDir === "asc"
                                ? "ascending"
                                : "descending"
                              : "none"
                          }
                          className={`px-4 py-3 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground ${
                            col.align === "right" ? "text-right" : "text-left"
                          }`}
                        >
                          <button
                            type="button"
                            onClick={() => toggleSort(col.key)}
                            className={`inline-flex items-center gap-1 transition hover:text-foreground ${
                              col.align === "right" ? "flex-row-reverse" : ""
                            }`}
                          >
                            <span>{col.label}</span>
                            {renderSortIcon(col.key)}
                          </button>
                        </th>
                      ))}
                      <th className="px-4 py-3 text-right text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                        Actions
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {visibleRates.length === 0 ? (
                      <tr>
                        <td colSpan={7} className="px-6 py-12 text-center">
                          <p className="text-sm font-medium text-foreground">
                            {rates.length === 0
                              ? `No rates found for region “${region}”`
                              : "No rates match your search or category filter"}
                          </p>
                          <p className="mt-1 text-xs text-muted-foreground">
                            {rates.length === 0
                              ? "Click “Add rate” to create custom rates for this region, or switch back to Default region."
                              : "Clear your filters to view all items."}
                          </p>
                          {(query || categoryFilter !== "all") && (
                            <Button
                              type="button"
                              variant="outline"
                              size="sm"
                              className="mt-3 rounded-xl text-xs"
                              onClick={() => {
                                setQuery("");
                                setCategoryFilter("all");
                              }}
                            >
                              Reset filters
                            </Button>
                          )}
                        </td>
                      </tr>
                    ) : (
                      visibleRates.map((item) => {
                        const catMeta = CATEGORY_META[item.category];
                        const storedCur = normalizeCurrency(item.currency);
                        const hasDraft = item.id in inlineDrafts;
                        const inputValue = hasDraft ? inlineDrafts[item.id] : String(item.rate);
                        const isDirty = hasDraft && Number(inputValue) !== item.rate;
                        const isSaving = savingIds.has(item.id);
                        const showPreview = preferences.currency !== storedCur;
                        const previewValue = showPreview
                          ? formatMoney(item.rate, preferences.currency, {
                              compact: false,
                              decimals: 2,
                              convertFrom: storedCur,
                            })
                          : null;
                        const canDelete = isAdmin || Boolean(item.is_custom);

                        return (
                          <tr
                            key={`${item.scope ?? "default"}-${item.id}`}
                            className="border-t border-border transition-colors hover:bg-[#f8fafc] dark:hover:bg-[#2C2F35]/60"
                          >
                            <td className="px-4 py-3 align-middle">
                              <span className="font-mono text-xs font-medium text-foreground">
                                {item.item_code}
                              </span>
                            </td>

                            <td className="px-4 py-3 align-middle">
                              <div className="flex flex-wrap items-center gap-2">
                                <span className="font-medium text-foreground">{item.item_name}</span>
                                {item.is_custom && (
                                  <span className="text-[11px] font-semibold text-[#0F766E] dark:text-white">
                                    Custom
                                  </span>
                                )}
                              </div>
                            </td>

                            <td className="px-4 py-3 align-middle">
                              <span className={`whitespace-nowrap text-xs font-semibold ${catMeta.textClass}`}>
                                {catMeta.short}
                              </span>
                            </td>

                            <td className="px-4 py-3 align-middle font-mono text-xs text-muted-foreground">
                              {item.unit}
                            </td>

                            <td className="px-4 py-3 text-right align-middle">
                              <div className="inline-flex flex-col items-end gap-0.5">
                                <div className="inline-flex items-center gap-1.5">
                                  <span className="text-[11px] font-medium text-muted-foreground">
                                    {storedCur}
                                  </span>
                                  <input
                                    type="number"
                                    min={0}
                                    step="any"
                                    disabled={isSaving}
                                    aria-label={`Update rate for ${item.item_name}`}
                                    value={inputValue}
                                    onChange={(e) => {
                                      const val = e.target.value;
                                      setInlineDrafts((prev) => ({ ...prev, [item.id]: val }));
                                    }}
                                    onKeyDown={(e) => {
                                      if (e.key === "Enter") {
                                        e.preventDefault();
                                        void saveInlineRate(item);
                                      } else if (e.key === "Escape") {
                                        e.preventDefault();
                                        revertInlineRate(item.id);
                                      }
                                    }}
                                    className={`h-8 w-28 rounded-lg border px-2.5 text-right font-mono text-xs text-foreground outline-none transition ${
                                      isDirty
                                        ? "border-primary bg-white dark:bg-[#1E2024]"
                                        : "border-border bg-[#f8fafc] focus:border-primary focus:bg-white dark:bg-[#18191C] dark:focus:bg-[#1E2024]"
                                    }`}
                                  />
                                  {isDirty && (
                                    <>
                                      <button
                                        type="button"
                                        disabled={isSaving}
                                        onClick={() => void saveInlineRate(item)}
                                        title="Save rate (Enter)"
                                        aria-label={`Save rate for ${item.item_name}`}
                                        className="grid size-7 place-items-center rounded-lg bg-[#0F766E] text-white transition hover:bg-[#115E59] disabled:opacity-50 dark:bg-white dark:text-[#18191C] dark:hover:bg-[#E5E7EB]"
                                      >
                                        {isSaving ? (
                                          <InlineSpinner />
                                        ) : (
                                          <Check className="size-3.5" aria-hidden="true" />
                                        )}
                                      </button>
                                      <button
                                        type="button"
                                        disabled={isSaving}
                                        onClick={() => revertInlineRate(item.id)}
                                        title="Revert (Esc)"
                                        aria-label={`Revert rate for ${item.item_name}`}
                                        className="grid size-7 place-items-center rounded-lg border border-border text-muted-foreground transition hover:bg-muted hover:text-foreground"
                                      >
                                        <RotateCcw className="size-3.5" aria-hidden="true" />
                                      </button>
                                    </>
                                  )}
                                </div>
                                {previewValue && (
                                  <span className="font-mono text-[10px] text-primary">
                                    ≈ {previewValue} / {item.unit}
                                  </span>
                                )}
                              </div>
                            </td>

                            <td className="px-4 py-3 align-middle text-xs text-muted-foreground">
                              {formatUpdatedDate(item.updated_at)}
                            </td>

                            <td className="px-4 py-3 text-right align-middle">
                              <div className="inline-flex items-center gap-1">
                                <button
                                  type="button"
                                  onClick={() => openEditModal(item)}
                                  title={isAdmin ? "Edit item details" : "Customize item details"}
                                  aria-label={`Edit details for ${item.item_name}`}
                                  className="grid size-8 place-items-center rounded-lg border border-transparent text-muted-foreground transition hover:border-border hover:bg-[#f8fafc] hover:text-foreground dark:hover:bg-[#18191C]"
                                >
                                  <Pencil className="size-3.5" aria-hidden="true" />
                                </button>
                                {canDelete && (
                                  <button
                                    type="button"
                                    onClick={() => setDeleteTarget(item)}
                                    title={item.is_custom && !isAdmin ? "Reset to default rate" : "Delete rate"}
                                    aria-label={
                                      item.is_custom && !isAdmin
                                        ? `Reset ${item.item_name} to default`
                                        : `Delete rate for ${item.item_name}`
                                    }
                                    className="grid size-8 place-items-center rounded-lg border border-transparent text-muted-foreground transition hover:border-destructive/30 hover:bg-rose-50 hover:text-destructive dark:hover:bg-[#381F22] dark:hover:text-[#FCA5A5]"
                                  >
                                    {item.is_custom && !isAdmin ? (
                                      <RotateCcw className="size-3.5" aria-hidden="true" />
                                    ) : (
                                      <Trash2 className="size-3.5" aria-hidden="true" />
                                    )}
                                  </button>
                                )}
                              </div>
                            </td>
                          </tr>
                        );
                      })
                    )}
                  </tbody>
                </table>
              </TableScrollRegion>
            </Card>
          )}
        </div>
      </main>

      {/* Add / Edit Rate Modal */}
      {modalMode && (
        <div
          className="fixed inset-0 z-[120] flex items-center justify-center bg-black/50 p-4 backdrop-blur-[2px]"
          onMouseDown={(e) => {
            if (e.target === e.currentTarget && !formBusy) {
              setModalMode(null);
              setEditingItem(null);
            }
          }}
        >
          <form
            role="dialog"
            aria-modal="true"
            aria-labelledby="rate-modal-title"
            onSubmit={submitForm}
            onMouseDown={(e) => e.stopPropagation()}
            className="w-full max-w-lg rounded-2xl border border-border bg-white p-6 shadow-xl dark:bg-[#25272B]"
          >
            <div className="flex items-start justify-between gap-4">
              <div>
                <h2 id="rate-modal-title" className="text-base font-semibold text-foreground">
                  {modalMode === "edit" ? `Edit ${editingItem?.item_code}` : "Add rate item"}
                </h2>
                <p className="mt-0.5 text-xs text-muted-foreground">
                  {isAdmin
                    ? "Save as a global system default or a personal override for your own account."
                    : "Saved to your personal rate library. Does not modify standard defaults for other users."}
                </p>
              </div>
              <button
                type="button"
                disabled={formBusy}
                aria-label="Close rate dialog"
                onClick={() => {
                  setModalMode(null);
                  setEditingItem(null);
                }}
                className="rounded-lg p-1.5 text-muted-foreground transition hover:bg-muted hover:text-foreground"
              >
                <X className="size-4" aria-hidden="true" />
              </button>
            </div>

            <div className="mt-5 grid gap-3.5 sm:grid-cols-2">
              <label className="block text-xs font-medium text-foreground-secondary">
                Item code
                <input
                  required
                  disabled={formBusy}
                  placeholder="e.g. CONC-M30"
                  value={formDraft.item_code}
                  onChange={(e) => setFormDraft((d) => ({ ...d, item_code: e.target.value.toUpperCase() }))}
                  className="mt-1.5 h-9 w-full rounded-xl border border-border bg-[#f8fafc] px-3 font-mono text-xs text-foreground dark:bg-[#18191C] dark:text-[#F1F2F4]"
                />
              </label>

              <label className="block text-xs font-medium text-foreground-secondary">
                Region
                <input
                  required
                  disabled={formBusy}
                  list="rate-region-options"
                  value={formDraft.region}
                  onChange={(e) => setFormDraft((d) => ({ ...d, region: e.target.value }))}
                  className="mt-1.5 h-9 w-full rounded-xl border border-border bg-[#f8fafc] px-3 text-xs text-foreground dark:bg-[#18191C] dark:text-[#F1F2F4]"
                />
                <datalist id="rate-region-options">
                  {REGION_PRESETS.map((r) => (
                    <option key={r} value={r} />
                  ))}
                </datalist>
              </label>

              <label className="block text-xs font-medium text-foreground-secondary sm:col-span-2">
                Item description
                <input
                  required
                  disabled={formBusy}
                  placeholder="e.g. Ready-mix concrete M30 (supply + place)"
                  value={formDraft.item_name}
                  onChange={(e) => setFormDraft((d) => ({ ...d, item_name: e.target.value }))}
                  className="mt-1.5 h-9 w-full rounded-xl border border-border bg-[#f8fafc] px-3 text-xs text-foreground dark:bg-[#18191C] dark:text-[#F1F2F4]"
                />
              </label>

              <label className="block text-xs font-medium text-foreground-secondary">
                Unit
                <input
                  required
                  disabled={formBusy}
                  list="rate-unit-options"
                  placeholder="m3"
                  value={formDraft.unit}
                  onChange={(e) => setFormDraft((d) => ({ ...d, unit: e.target.value }))}
                  className="mt-1.5 h-9 w-full rounded-xl border border-border bg-[#f8fafc] px-3 font-mono text-xs text-foreground dark:bg-[#18191C] dark:text-[#F1F2F4]"
                />
                <datalist id="rate-unit-options">
                  {UNIT_PRESETS.map((u) => (
                    <option key={u} value={u} />
                  ))}
                </datalist>
              </label>

              <div className="grid grid-cols-5 gap-2">
                <label className="col-span-3 block text-xs font-medium text-foreground-secondary">
                  Rate
                  <input
                    required
                    type="number"
                    min={0}
                    step="any"
                    disabled={formBusy}
                    placeholder="0"
                    value={formDraft.rate}
                    onChange={(e) => setFormDraft((d) => ({ ...d, rate: e.target.value }))}
                    className="mt-1.5 h-9 w-full rounded-xl border border-border bg-[#f8fafc] px-3 font-mono text-xs text-foreground dark:bg-[#18191C] dark:text-[#F1F2F4]"
                  />
                </label>

                <label className="col-span-2 block text-xs font-medium text-foreground-secondary">
                  Currency
                  <span className="relative mt-1.5 block">
                    <select
                      disabled={formBusy}
                      value={formDraft.currency}
                      onChange={(e) =>
                        setFormDraft((d) => ({ ...d, currency: normalizeCurrency(e.target.value) }))
                      }
                      className="h-9 w-full appearance-none rounded-xl border border-border bg-[#f8fafc] pl-2.5 pr-7 font-mono text-xs text-foreground dark:bg-[#18191C] dark:text-[#F1F2F4]"
                    >
                      {CURRENCY_OPTIONS.map((cur) => (
                        <option key={cur} value={cur}>
                          {cur}
                        </option>
                      ))}
                    </select>
                    <ChevronDown
                      className="pointer-events-none absolute right-2 top-1/2 size-3 -translate-y-1/2 text-muted-foreground"
                      aria-hidden="true"
                    />
                  </span>
                </label>
              </div>

              {isAdmin && modalMode === "add" && (
                <div className="sm:col-span-2">
                  <p className="mb-1.5 text-xs font-medium text-foreground-secondary">Save scope</p>
                  <div className="grid grid-cols-2 gap-2" role="radiogroup" aria-label="Rate save scope">
                    {(["default", "custom"] as const).map((sc) => {
                      const active = formDraft.scope === sc;
                      return (
                        <button
                          key={sc}
                          type="button"
                          role="radio"
                          aria-checked={active}
                          onClick={() => setFormDraft((d) => ({ ...d, scope: sc }))}
                          className={`rounded-xl border px-3 py-2 text-left text-xs transition ${
                            active
                              ? "border-primary bg-primary/10 font-semibold text-primary"
                              : "border-border bg-[#f8fafc] text-foreground-secondary dark:bg-[#18191C]"
                          }`}
                        >
                          {sc === "default" ? "Global default" : "Personal override"}
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}
            </div>

            {formError && (
              <p role="alert" className="mt-3 text-xs text-destructive">
                {formError}
              </p>
            )}

            <div className="mt-6 flex justify-end gap-2.5">
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={formBusy}
                onClick={() => {
                  setModalMode(null);
                  setEditingItem(null);
                }}
              >
                Cancel
              </Button>
              <Button
                type="submit"
                size="sm"
                disabled={formBusy}
                className="gap-1.5 bg-[#0F766E] text-white hover:bg-[#115E59] dark:bg-white dark:text-[#18191C] dark:hover:bg-[#E5E7EB]"
              >
                {formBusy && <InlineSpinner />}
                {modalMode === "edit" ? "Save changes" : "Add rate"}
              </Button>
            </div>
          </form>
        </div>
      )}

      {/* Delete / Reset Confirmation Modal */}
      {deleteTarget && (
        <div
          className="fixed inset-0 z-[120] flex items-center justify-center bg-black/50 p-4 backdrop-blur-[2px]"
          onMouseDown={(e) => {
            if (e.target === e.currentTarget && !deleteBusy) setDeleteTarget(null);
          }}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="delete-rate-title"
            onMouseDown={(e) => e.stopPropagation()}
            className="w-full max-w-md rounded-2xl border border-border bg-white p-6 shadow-xl dark:bg-[#25272B]"
          >
            <div className="flex items-start justify-between gap-4">
              <div>
                <h2
                  id="delete-rate-title"
                  className={`text-base font-semibold ${
                    deleteTarget.is_custom && !isAdmin ? "text-foreground" : "text-destructive"
                  }`}
                >
                  {deleteTarget.is_custom && !isAdmin ? "Reset to default rate?" : "Delete rate item?"}
                </h2>
                <p className="mt-1.5 text-xs leading-relaxed text-muted-foreground">
                  {deleteTarget.is_custom && !isAdmin ? (
                    <>
                      Remove your personal override for{" "}
                      <strong className="font-mono text-foreground">{deleteTarget.item_code}</strong>{" "}
                      and fall back to the standard default rate (if available).
                    </>
                  ) : (
                    <>
                      Remove <strong className="font-mono text-foreground">{deleteTarget.item_code}</strong>{" "}
                      ({deleteTarget.item_name})? Future cost estimates will fall back to planning defaults or mark it unpriced.
                    </>
                  )}
                </p>
              </div>
              <button
                type="button"
                disabled={deleteBusy}
                aria-label="Close confirmation"
                onClick={() => setDeleteTarget(null)}
                className="rounded-lg p-1.5 text-muted-foreground transition hover:bg-muted hover:text-foreground"
              >
                <X className="size-4" aria-hidden="true" />
              </button>
            </div>

            <div className="mt-5 flex justify-end gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={deleteBusy}
                onClick={() => setDeleteTarget(null)}
              >
                Cancel
              </Button>
              <Button
                type="button"
                variant={deleteTarget.is_custom && !isAdmin ? "default" : "destructive"}
                size="sm"
                disabled={deleteBusy}
                onClick={() => void confirmDelete()}
                className="gap-1.5"
              >
                {deleteBusy && <InlineSpinner />}
                {deleteTarget.is_custom && !isAdmin ? "Reset rate" : "Delete rate"}
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
