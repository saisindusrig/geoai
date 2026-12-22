"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  ArrowLeft,
  ArrowUpRight,
  BookOpen,
  Calculator,
  Compass,
  FileDown,
  FileUp,
  HelpCircle,
  Keyboard,
  Layers,
  Plus,
  Search,
  ShieldCheck,
  Sparkles,
  Terminal,
  X,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import BrandLogo from "@/components/brand/BrandLogo";
import { HELP_TOPICS, type HelpTopicSlug } from "@/lib/help-topics";

const TOPIC_ICONS: Record<HelpTopicSlug, LucideIcon> = {
  "quick-start": Compass,
  "what-you-can-build": Layers,
  examples: Sparkles,
  "uploading-files": FileUp,
  "units-money-prices": Calculator,
  statuses: ShieldCheck,
  downloads: FileDown,
  controls: Keyboard,
  faq: BookOpen,
  engineers: Terminal,
};

export default function HelpShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [searchFocused, setSearchFocused] = useState(false);

  const activeTopic = useMemo(() => {
    const clean = (pathname || "/help").replace(/\/+$/, "") || "/help";
    return HELP_TOPICS.find((t) => t.href === clean) ?? HELP_TOPICS[0];
  }, [pathname]);

  const searchMatches = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return [];
    return HELP_TOPICS.filter(
      (t) =>
        t.label.toLowerCase().includes(q) ||
        t.summary.toLowerCase().includes(q) ||
        t.keywords.some((k) => k.includes(q)),
    );
  }, [query]);

  return (
    <div className="flex min-h-0 w-full flex-1 flex-col overflow-hidden bg-white text-foreground dark:bg-[#18191C]">
      {/* Single clean docs header */}
      <header className="flex shrink-0 flex-wrap items-center justify-between gap-3 border-b border-border bg-white px-5 py-3 lg:px-8 dark:bg-[#1D1F23]">
        <div className="flex min-w-0 items-center gap-2.5">
          <Link
            href="/dashboard"
            aria-label="StruvoCivil home"
            title="Dashboard"
            className="grid size-8 shrink-0 place-items-center rounded-lg transition hover:bg-muted"
          >
            <BrandLogo variant="icon" className="w-7" decorative />
          </Link>
          <Link
            href="/dashboard"
            className="inline-flex shrink-0 items-center gap-1.5 rounded-xl border border-border bg-white px-3 py-1.5 text-xs font-semibold text-foreground-secondary transition hover:border-[#cbd5e1] hover:bg-[#f8fafc] dark:bg-[#25272B] dark:hover:border-[#4A505A] dark:hover:bg-[#2E3137]"
          >
            <ArrowLeft className="size-3.5" aria-hidden="true" />
            Dashboard
          </Link>
          <span className="text-xs text-muted-foreground">/</span>
          <Link
            href="/help"
            className="inline-flex shrink-0 items-center gap-1.5 text-sm font-semibold tracking-tight text-foreground hover:text-primary"
          >
            <HelpCircle className="size-4 text-primary" aria-hidden="true" />
            <span>Help</span>
          </Link>
          {activeTopic.slug !== "quick-start" && (
            <>
              <span className="hidden text-xs text-muted-foreground sm:inline">/</span>
              <span className="hidden truncate text-sm font-medium text-muted-foreground sm:inline">
                {activeTopic.label}
              </span>
            </>
          )}
        </div>

        <div className="flex w-full flex-wrap items-center gap-2 sm:w-auto sm:flex-nowrap">
          <div className="relative min-w-[200px] flex-1 sm:w-72 sm:flex-initial">
            <Search
              className="pointer-events-none absolute left-3 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground"
              aria-hidden="true"
            />
            <input
              type="text"
              value={query}
              onFocus={() => setSearchFocused(true)}
              onBlur={() => window.setTimeout(() => setSearchFocused(false), 160)}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && searchMatches[0]) {
                  router.push(searchMatches[0].href);
                  setQuery("");
                  setSearchFocused(false);
                } else if (e.key === "Escape") {
                  setQuery("");
                  setSearchFocused(false);
                }
              }}
              placeholder="Jump to a help topic…"
              aria-label="Search help topics"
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

            {searchFocused && query.trim() !== "" && (
              <div
                role="listbox"
                aria-label="Matching help topics"
                className="absolute right-0 left-0 top-10 z-50 rounded-xl border border-border bg-white p-1.5 shadow-lg dark:bg-[#25272B]"
              >
                {searchMatches.length === 0 ? (
                  <p className="px-3 py-2 text-xs text-muted-foreground">
                    No topic matches “{query}”. Try “sketch”, “cost”, “PDF”, or “feet”.
                  </p>
                ) : (
                  searchMatches.map((topic) => {
                    const Icon = TOPIC_ICONS[topic.slug];
                    return (
                      <button
                        key={topic.slug}
                        type="button"
                        onMouseDown={(e) => {
                          e.preventDefault();
                          router.push(topic.href);
                          setQuery("");
                          setSearchFocused(false);
                        }}
                        className="flex w-full items-start gap-2.5 rounded-lg px-2.5 py-2 text-left transition hover:bg-muted"
                      >
                        <Icon className="mt-0.5 size-3.5 shrink-0 text-primary" aria-hidden="true" />
                        <div className="min-w-0">
                          <p className="text-xs font-semibold text-foreground">{topic.label}</p>
                          <p className="truncate text-[11px] text-muted-foreground">{topic.summary}</p>
                        </div>
                      </button>
                    );
                  })
                )}
              </div>
            )}
          </div>

          <Link
            href="/settings"
            className="inline-flex h-9 shrink-0 items-center rounded-xl border border-border bg-white px-3 text-xs font-medium text-foreground-secondary transition hover:bg-muted hover:text-foreground dark:bg-[#25272B]"
          >
            Settings
          </Link>
          <Link
            href="/projects/new"
            className="inline-flex h-9 shrink-0 items-center gap-1.5 rounded-xl bg-[#0F766E] px-3.5 text-xs font-semibold text-white transition hover:bg-[#115E59] dark:bg-white dark:text-[#18191C] dark:hover:bg-[#E5E7EB]"
          >
            <Plus className="size-3.5" aria-hidden="true" />
            New project
          </Link>
        </div>
      </header>

      <div className="flex min-h-0 flex-1 flex-col overflow-hidden lg:flex-row">
        {/* Left topic navigation */}
        <aside className="shrink-0 border-b border-border bg-[#f8fafc] px-3 py-3 lg:flex lg:h-full lg:w-64 lg:flex-col lg:justify-between lg:overflow-y-auto lg:border-r lg:border-b-0 lg:px-4 lg:py-6 dark:bg-[#1B1D21]">
          <nav aria-label="Help topics" className="flex gap-1 overflow-x-auto lg:flex-col lg:gap-0.5">
            <p className="hidden px-3 pb-2 text-[10.5px] font-semibold uppercase tracking-wider text-muted-foreground lg:block">
              Topics
            </p>
            {HELP_TOPICS.map((topic) => {
              const Icon = TOPIC_ICONS[topic.slug];
              const isActive = activeTopic.slug === topic.slug;
              return (
                <Link
                  key={topic.slug}
                  href={topic.href}
                  aria-current={isActive ? "page" : undefined}
                  className={`flex shrink-0 items-center gap-2.5 rounded-xl px-3 py-2 text-xs font-medium transition ${
                    isActive
                      ? "bg-primary/10 font-semibold text-primary"
                      : "text-foreground-secondary hover:bg-muted/70 hover:text-foreground"
                  }`}
                >
                  <Icon
                    className={`size-4 shrink-0 ${isActive ? "text-primary" : "text-muted-foreground"}`}
                    aria-hidden="true"
                  />
                  <span>{topic.label}</span>
                </Link>
              );
            })}
          </nav>

          <div className="hidden border-t border-border pt-4 lg:block">
            <p className="px-3 pb-2 text-[10.5px] font-semibold uppercase tracking-wider text-muted-foreground">
              Shortcuts
            </p>
            <div className="space-y-0.5">
              {[
                { href: "/settings?tab=engineering", label: "Units & Currency" },
                { href: "/admin/rates", label: "Material Prices" },
                { href: "/about", label: "About StruvoCivil" },
                { href: "/privacy", label: "Privacy Policy" },
              ].map((link) => (
                <Link
                  key={link.href}
                  href={link.href}
                  className="flex items-center justify-between rounded-xl px-3 py-2 text-xs font-medium text-foreground-secondary transition hover:bg-muted/70 hover:text-foreground"
                >
                  <span>{link.label}</span>
                  <ArrowUpRight className="size-3.5 text-muted-foreground" aria-hidden="true" />
                </Link>
              ))}
            </div>
          </div>
        </aside>

        {/* Full-width open editorial document body */}
        <main className="min-h-0 min-w-0 flex-1 overflow-y-auto bg-white px-6 py-8 pb-20 lg:px-10 lg:py-9 dark:bg-[#18191C]">
          <article className="w-full space-y-10">{children}</article>
        </main>
      </div>
    </div>
  );
}
