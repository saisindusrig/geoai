"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import {
  ArrowLeft,
  ArrowRight,
  ArrowUpRight,
  Box,
  Calculator,
  ChevronRight,
  Compass,
  Layers,
  Plus,
  Search,
  ShieldCheck,
  Sparkles,
  Upload,
  X,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import PublicSiteFooter from "@/components/landing/PublicSiteFooter";
import PublicHeroContours from "@/components/public/PublicHeroContours";
import PublicSiteHeader from "@/components/public/PublicSiteHeader";
import { appEntryPath, loginPath } from "@/lib/auth-routes";
import {
  FEATURED_ARTICLES,
  PUBLIC_HELP_CATEGORIES,
  PUBLIC_HELP_FAQS,
  QUICK_SEARCH_TAGS,
  getArticlesByCategory,
  getPublicHelpArticle,
  getPublicHelpCategory,
  searchPublicHelp,
  type PublicHelpCategory,
  type PublicHelpCategoryId,
} from "@/lib/public-help-content";

const CATEGORY_ICONS: Record<PublicHelpCategory["icon"], LucideIcon> = {
  compass: Compass,
  layers: Layers,
  upload: Upload,
  cube: Box,
  calculator: Calculator,
  shield: ShieldCheck,
};

function syncUrl(
  next: { articleId?: string | null; categoryId?: PublicHelpCategoryId | null },
  mode: "push" | "replace" = "push",
) {
  if (typeof window === "undefined") return;
  const params = new URLSearchParams();
  if (next.articleId) {
    params.set("article", next.articleId);
  } else if (next.categoryId) {
    params.set("category", next.categoryId);
  }
  const search = params.toString();
  const nextUrl = search ? `/help-center?${search}` : "/help-center";
  const currentUrl = `${window.location.pathname}${window.location.search}`;
  if (nextUrl === currentUrl) return;
  window.history[mode === "push" ? "pushState" : "replaceState"](null, "", nextUrl);
}

export default function PublicHelpCenter() {
  const scrollRef = useRef<HTMLDivElement>(null);
  const searchInputRef = useRef<HTMLInputElement>(null);
  const mainRef = useRef<HTMLDivElement>(null);

  const [query, setQuery] = useState("");
  const [activeCategoryId, setActiveCategoryId] = useState<PublicHelpCategoryId | null>(null);
  const [activeArticleId, setActiveArticleId] = useState<string | null>(null);
  const [openFaqId, setOpenFaqId] = useState<string | null>(PUBLIC_HELP_FAQS[0]?.id ?? null);

  const trimmedQuery = query.trim();
  const isSearching = trimmedQuery.length > 0;

  const searchResults = useMemo(() => searchPublicHelp(trimmedQuery), [trimmedQuery]);
  const activeArticle = useMemo(
    () => (activeArticleId ? getPublicHelpArticle(activeArticleId) ?? null : null),
    [activeArticleId],
  );
  const activeCategory = useMemo(() => {
    if (activeArticle) return getPublicHelpCategory(activeArticle.categoryId) ?? null;
    if (activeCategoryId) return getPublicHelpCategory(activeCategoryId) ?? null;
    return null;
  }, [activeArticle, activeCategoryId]);

  const categoryArticles = useMemo(
    () => (activeCategoryId ? getArticlesByCategory(activeCategoryId) : []),
    [activeCategoryId],
  );

  const relatedArticles = useMemo(
    () => (activeArticle ? getArticlesByCategory(activeArticle.categoryId) : []),
    [activeArticle],
  );

  const scrollToMain = useCallback(() => {
    const container = scrollRef.current;
    const target = mainRef.current;
    if (!container || !target) return;
    const top = Math.max(0, target.offsetTop - 72);
    if (typeof container.scrollTo === "function") {
      container.scrollTo({ top, behavior: "smooth" });
    } else {
      container.scrollTop = top;
    }
  }, []);

  const resetHome = useCallback(() => {
    setQuery("");
    setActiveCategoryId(null);
    setActiveArticleId(null);
    syncUrl({}, "push");
  }, []);

  const openCategory = useCallback(
    (id: PublicHelpCategoryId) => {
      setQuery("");
      setActiveArticleId(null);
      setActiveCategoryId(id);
      syncUrl({ categoryId: id }, "push");
      scrollToMain();
    },
    [scrollToMain],
  );

  const openArticle = useCallback(
    (articleId: string) => {
      const article = getPublicHelpArticle(articleId);
      if (!article) return;
      setQuery("");
      setActiveCategoryId(article.categoryId);
      setActiveArticleId(article.id);
      syncUrl({ articleId: article.id }, "push");
      scrollToMain();
    },
    [scrollToMain],
  );

  const applyQuickTag = useCallback(
    (tagQuery: string) => {
      setActiveArticleId(null);
      setActiveCategoryId(null);
      setQuery(tagQuery);
      syncUrl({}, "push");
      scrollToMain();
    },
    [scrollToMain],
  );

  useEffect(() => {
    const applyFromLocation = (clearSearchQuery: boolean) => {
      const params = new URLSearchParams(window.location.search);
      const articleParam = params.get("article");
      const categoryParam = params.get("category");

      if (articleParam) {
        const matchedArticle = getPublicHelpArticle(articleParam);
        if (matchedArticle) {
          setActiveArticleId(matchedArticle.id);
          setActiveCategoryId(matchedArticle.categoryId);
          if (clearSearchQuery) setQuery("");
          return;
        }
      }

      if (categoryParam) {
        const matchedCategory = getPublicHelpCategory(categoryParam as PublicHelpCategoryId);
        if (matchedCategory) {
          setActiveCategoryId(matchedCategory.id);
          setActiveArticleId(null);
          if (clearSearchQuery) setQuery("");
          return;
        }
      }

      setActiveArticleId(null);
      setActiveCategoryId(null);
      if (clearSearchQuery) setQuery("");
    };

    applyFromLocation(false);

    const onPopState = () => {
      applyFromLocation(true);
    };

    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      const isEditable =
        target?.tagName === "INPUT" ||
        target?.tagName === "TEXTAREA" ||
        target?.isContentEditable;

      if (event.key === "/" && !isEditable && !event.metaKey && !event.ctrlKey && !event.altKey) {
        event.preventDefault();
        searchInputRef.current?.focus();
      } else if (event.key === "Escape") {
        if (event.defaultPrevented) return;
        if (isSearching) {
          setQuery("");
        } else if (activeArticle) {
          openCategory(activeArticle.categoryId);
        } else if (activeCategory) {
          resetHome();
        }
      }
    };

    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [activeArticle, activeCategory, isSearching, openCategory, resetHome]);

  const totalSearchHits = searchResults.articles.length + searchResults.faqs.length;

  return (
    <div ref={scrollRef} className="sc-pub-page hc-page">
      <PublicSiteHeader active="help" sectionLabel="Help Center" onSectionClick={resetHome} />

      <section className="hc-hero" aria-labelledby="hc-hero-heading">
        <PublicHeroContours viewBox="0 0 1440 360" opacity={0.55} />

        <div className="hc-hero-inner">
          <span className="sc-pub-badge hc-hero-badge">Open to everyone · No sign-in required</span>
          <h1 id="hc-hero-heading">Hi, how can we help?</h1>
          <p className="hc-hero-sub">
            Clear guides, common questions, and export help for StruvoCivil visitors.
          </p>

          <div className="hc-search-wrap">
            <Search size={19} strokeWidth={1.85} className="hc-search-icon" aria-hidden="true" />
            <input
              ref={searchInputRef}
              type="search"
              value={query}
              onChange={(event) => {
                setQuery(event.target.value);
                if (event.target.value.trim()) {
                  setActiveArticleId(null);
                  setActiveCategoryId(null);
                }
              }}
              placeholder="Search guides or FAQs…"
              aria-label="Search Help Center"
              className="hc-search-input"
            />
            {query && (
              <button
                type="button"
                aria-label="Clear search"
                className="hc-search-clear"
                onClick={() => {
                  setQuery("");
                  searchInputRef.current?.focus();
                }}
              >
                <X size={16} strokeWidth={1.85} aria-hidden="true" />
              </button>
            )}
          </div>

          <div className="hc-tags-row" aria-label="Popular topics">
            <span className="hc-tags-label">Explore topics:</span>
            <div className="hc-tags-rail">
              {QUICK_SEARCH_TAGS.map((tag) => {
                const active = trimmedQuery.toLowerCase() === tag.query.toLowerCase();
                return (
                  <button
                    key={tag.label}
                    type="button"
                    data-active={active}
                    className="hc-tag-pill"
                    onClick={() => applyQuickTag(tag.query)}
                  >
                    {tag.label}
                  </button>
                );
              })}
            </div>
          </div>

          <p className="hc-hero-tour">
            <span>Prefer a visual tour?</span>
            <Link href="/walkthrough" className="hc-hero-tour-link">
              <span>Watch product walkthrough</span>
              <ArrowRight size={14} strokeWidth={1.85} aria-hidden="true" />
            </Link>
          </p>
        </div>
      </section>

      <div ref={mainRef} className="hc-main">
        <div role="status" aria-live="polite" className="sr-only">
          {isSearching
            ? totalSearchHits === 0
              ? `No results for ${trimmedQuery}`
              : `${totalSearchHits} ${totalSearchHits === 1 ? "result" : "results"} for ${trimmedQuery}`
            : ""}
        </div>
        {isSearching ? (
          <section aria-labelledby="hc-search-heading">
            <div className="hc-view-bar">
              <div className="hc-breadcrumbs" aria-label="Breadcrumb">
                <button type="button" className="hc-breadcrumb-btn" onClick={resetHome}>
                  Help Center
                </button>
                <ChevronRight size={14} strokeWidth={1.85} aria-hidden="true" />
                <span className="hc-breadcrumb-current">Search results</span>
              </div>
              <button type="button" className="hc-back-btn" onClick={resetHome}>
                <ArrowLeft size={14} strokeWidth={1.85} aria-hidden="true" />
                All topics
              </button>
            </div>

            <div className="hc-list-header">
              <h2 id="hc-search-heading">
                {totalSearchHits === 0
                  ? `No results for “${trimmedQuery}”`
                  : `${totalSearchHits} ${totalSearchHits === 1 ? "result" : "results"} for “${trimmedQuery}”`}
              </h2>
              <p>
                {totalSearchHits === 0
                  ? "Try a simpler word like sketch, terrain, export, BOQ, status, or privacy."
                  : "Browse matching guides and quick answers below."}
              </p>
            </div>

            {totalSearchHits === 0 ? (
              <div className="hc-empty-state">
                <h3>We couldn’t find an exact match</h3>
                <p>Explore one of the popular topics above or return to all Help Center categories.</p>
                <div className="mt-5 flex flex-wrap justify-center gap-3">
                  <button type="button" className="sc-btn-secondary" onClick={resetHome}>
                    Browse all topics
                  </button>
                  <button
                    type="button"
                    className="sc-btn-primary"
                    onClick={() => openArticle("first-project-guide")}
                  >
                    Read Beginner&apos;s Guide
                  </button>
                </div>
              </div>
            ) : (
              <>
                {searchResults.articles.length > 0 && (
                  <div className="hc-result-group">
                    <h3 className="hc-result-group-title">Guides &amp; articles</h3>
                    <div className="hc-article-list">
                      {searchResults.articles.map((article) => {
                        const cat = getPublicHelpCategory(article.categoryId);
                        return (
                          <button
                            key={article.id}
                            type="button"
                            className="hc-article-row"
                            onClick={() => openArticle(article.id)}
                          >
                            <div>
                              <div className="hc-article-row-meta">
                                <span>{cat?.title}</span>
                                <span className="hc-article-row-time">· {article.readTime}</span>
                              </div>
                              <h3>{article.title}</h3>
                              <p>{article.summary}</p>
                            </div>
                            <ChevronRight
                              size={18}
                              strokeWidth={1.85}
                              className="hc-article-row-arrow"
                              aria-hidden="true"
                            />
                          </button>
                        );
                      })}
                    </div>
                  </div>
                )}

                {searchResults.faqs.length > 0 && (
                  <div className="hc-result-group">
                    <h3 className="hc-result-group-title">Quick answers</h3>
                    <div className="hc-faq-list">
                      {searchResults.faqs.map((faq) => {
                        const isOpen = openFaqId === faq.id;
                        return (
                          <div key={faq.id} className="hc-faq-item" data-open={isOpen}>
                            <button
                              type="button"
                              id={`search-faq-q-${faq.id}`}
                              className="hc-faq-trigger"
                              aria-expanded={isOpen}
                              aria-controls={`search-faq-a-${faq.id}`}
                              onClick={() => setOpenFaqId(isOpen ? null : faq.id)}
                            >
                              <span>{faq.question}</span>
                              <span className="hc-faq-plus" aria-hidden="true">
                                <Plus size={15} strokeWidth={1.85} />
                              </span>
                            </button>
                            <div
                              id={`search-faq-a-${faq.id}`}
                              role="region"
                              aria-labelledby={`search-faq-q-${faq.id}`}
                              className="hc-faq-panel"
                              hidden={!isOpen}
                            >
                              <p>{faq.answer}</p>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                )}
              </>
            )}
          </section>
        ) : activeArticle && activeCategory ? (
          <section aria-labelledby="hc-article-heading">
            <div className="hc-view-bar">
              <div className="hc-breadcrumbs" aria-label="Breadcrumb">
                <button type="button" className="hc-breadcrumb-btn" onClick={resetHome}>
                  Help Center
                </button>
                <ChevronRight size={14} strokeWidth={1.85} aria-hidden="true" />
                <button
                  type="button"
                  className="hc-breadcrumb-btn"
                  onClick={() => openCategory(activeCategory.id)}
                >
                  {activeCategory.title}
                </button>
                <ChevronRight size={14} strokeWidth={1.85} aria-hidden="true" />
                <span className="hc-breadcrumb-current">{activeArticle.title}</span>
              </div>
              <button
                type="button"
                className="hc-back-btn"
                onClick={() => openCategory(activeCategory.id)}
              >
                <ArrowLeft size={14} strokeWidth={1.85} aria-hidden="true" />
                {activeCategory.title}
              </button>
            </div>

            <div className="hc-article-layout">
              <article className="hc-article-body">
                <div className="hc-article-eyebrow">
                  <span>{activeCategory.title}</span>
                  <span aria-hidden="true">·</span>
                  <span>{activeArticle.readTime}</span>
                </div>
                <h1 id="hc-article-heading">{activeArticle.title}</h1>
                <p className="hc-article-lead">{activeArticle.summary}</p>

                {activeArticle.sections.map((section) => (
                  <div key={section.heading} className="hc-article-section">
                    <h2>{section.heading}</h2>
                    {section.body && <p>{section.body}</p>}
                    {section.bullets && (
                      <ul>
                        {section.bullets.map((item) => (
                          <li key={item}>{item}</li>
                        ))}
                      </ul>
                    )}
                  </div>
                ))}

                {activeArticle.note && (
                  <aside className="hc-article-note">
                    <strong>{activeArticle.note.title}</strong>
                    <p>{activeArticle.note.text}</p>
                  </aside>
                )}
              </article>

              <aside className="hc-article-aside" aria-label="In this category">
                <h3>In {activeCategory.title}</h3>
                <div className="hc-related-list">
                  {relatedArticles.map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      data-active={item.id === activeArticle.id}
                      className="hc-related-btn"
                      onClick={() => openArticle(item.id)}
                    >
                      {item.title}
                    </button>
                  ))}
                </div>

                <hr className="hc-aside-divider" />
                <p className="text-[13px] leading-relaxed text-[#475569]">
                  Already have an account? Sign in for full in-app controls, keyboard shortcuts, and project settings.
                </p>
                <Link href={loginPath("/help")} className="hc-aside-help-link">
                  Open workspace docs
                  <ArrowUpRight size={14} strokeWidth={1.85} aria-hidden="true" />
                </Link>
              </aside>
            </div>
          </section>
        ) : activeCategory ? (
          <section aria-labelledby="hc-category-heading">
            <div className="hc-view-bar">
              <div className="hc-breadcrumbs" aria-label="Breadcrumb">
                <button type="button" className="hc-breadcrumb-btn" onClick={resetHome}>
                  Help Center
                </button>
                <ChevronRight size={14} strokeWidth={1.85} aria-hidden="true" />
                <span className="hc-breadcrumb-current">{activeCategory.title}</span>
              </div>
              <button type="button" className="hc-back-btn" onClick={resetHome}>
                <ArrowLeft size={14} strokeWidth={1.85} aria-hidden="true" />
                All topics
              </button>
            </div>

            <div className="hc-list-header">
              <h2 id="hc-category-heading">{activeCategory.title}</h2>
              <p>{activeCategory.description}</p>
            </div>

            <div className="hc-result-group">
              <div className="hc-article-list">
                {categoryArticles.map((article) => (
                  <button
                    key={article.id}
                    type="button"
                    className="hc-article-row"
                    onClick={() => openArticle(article.id)}
                  >
                    <div>
                      <div className="hc-article-row-meta">
                        <span className="hc-article-row-time">{article.readTime}</span>
                      </div>
                      <h3>{article.title}</h3>
                      <p>{article.summary}</p>
                    </div>
                    <ChevronRight
                      size={18}
                      strokeWidth={1.85}
                      className="hc-article-row-arrow"
                      aria-hidden="true"
                    />
                  </button>
                ))}
              </div>
            </div>
          </section>
        ) : (
          <>
            <section aria-label="Featured guides">
              <div className="hc-featured-grid">
                {FEATURED_ARTICLES.map((item) => {
                  const Icon = item.icon === "sparkles" ? Sparkles : ShieldCheck;
                  return (
                    <button
                      key={item.articleId}
                      type="button"
                      className="hc-featured-card"
                      onClick={() => openArticle(item.articleId)}
                    >
                      <span className="hc-featured-icon" aria-hidden="true">
                        <Icon size={24} strokeWidth={1.85} />
                      </span>
                      <div>
                        <span className="hc-featured-eyebrow">{item.eyebrow}</span>
                        <h2>{item.title}</h2>
                        <p>{item.description}</p>
                        <span className="hc-card-link">
                          {item.cta}
                          <ArrowRight size={14} strokeWidth={1.85} aria-hidden="true" />
                        </span>
                      </div>
                    </button>
                  );
                })}
              </div>
            </section>

            <section className="hc-section" aria-labelledby="hc-topics-heading">
              <div className="hc-section-head">
                <h2 id="hc-topics-heading">Common Topics</h2>
                <p>Browse by topic. Every guide opens without signing in.</p>
              </div>

              <div className="hc-category-grid">
                {PUBLIC_HELP_CATEGORIES.map((category) => {
                  const Icon = CATEGORY_ICONS[category.icon];
                  const count = getArticlesByCategory(category.id).length;
                  return (
                    <button
                      key={category.id}
                      type="button"
                      className="hc-category-card"
                      onClick={() => openCategory(category.id)}
                    >
                      <span className="hc-cat-icon" aria-hidden="true">
                        <Icon size={21} strokeWidth={1.85} />
                      </span>
                      <h3>{category.title}</h3>
                      <p>{category.description}</p>
                      <span className="hc-cat-count">
                        See all {count} {count === 1 ? "article" : "articles"}
                        <ChevronRight size={14} strokeWidth={1.85} aria-hidden="true" />
                      </span>
                    </button>
                  );
                })}
              </div>
            </section>

            <section className="hc-section" aria-labelledby="hc-faq-heading">
              <div className="hc-section-head">
                <h2 id="hc-faq-heading">Frequently Asked Questions</h2>
                <p>Quick answers for visitors evaluating StruvoCivil.</p>
              </div>

              <div className="hc-faq-list">
                {PUBLIC_HELP_FAQS.map((faq) => {
                  const isOpen = openFaqId === faq.id;
                  return (
                    <div key={faq.id} className="hc-faq-item" data-open={isOpen}>
                      <button
                        type="button"
                        id={`hc-faq-q-${faq.id}`}
                        className="hc-faq-trigger"
                        aria-expanded={isOpen}
                        aria-controls={`hc-faq-a-${faq.id}`}
                        onClick={() => setOpenFaqId(isOpen ? null : faq.id)}
                      >
                        <span>{faq.question}</span>
                        <span className="hc-faq-plus" aria-hidden="true">
                          <Plus size={15} strokeWidth={1.85} />
                        </span>
                      </button>
                      <div
                        id={`hc-faq-a-${faq.id}`}
                        role="region"
                        aria-labelledby={`hc-faq-q-${faq.id}`}
                        className="hc-faq-panel"
                        hidden={!isOpen}
                      >
                        <p>{faq.answer}</p>
                      </div>
                    </div>
                  );
                })}
              </div>
            </section>
          </>
        )}

        <section className="sc-pub-callout hc-callout" aria-labelledby="hc-callout-heading">
          <div>
            <h2 id="hc-callout-heading">Ready to explore your own site in 3D?</h2>
            <p>
              Launch StruvoCivil when you are ready to model a project, review live quantities, or export CAD and PDF packages.
            </p>
          </div>
          <div className="sc-pub-callout-actions">
            <Link href={appEntryPath("/dashboard")} className="sc-btn-primary">
              Launch StruvoCivil
            </Link>
            <Link href="/" className="sc-btn-secondary">
              Back to website
            </Link>
          </div>
        </section>
      </div>

      <PublicSiteFooter width="site" />
    </div>
  );
}
