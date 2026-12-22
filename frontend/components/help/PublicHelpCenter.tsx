"use client";

import { useEffect, useMemo, useRef, useState } from "react";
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
  Menu,
  Plus,
  Search,
  ShieldCheck,
  Sparkles,
  Upload,
  X,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import BrandWordmark from "@/components/landing/BrandWordmark";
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

const CONTOUR_PATHS = Array.from({ length: 12 }, (_, i) => {
  const y = 30 + i * 28;
  return `M-40 ${y + 36} Q260 ${y - 42 + (i % 3) * 14} 620 ${y + 18} T1240 ${y - 18} T1600 ${y + 24}`;
});

export default function PublicHelpCenter() {
  const scrollRef = useRef<HTMLDivElement>(null);
  const searchInputRef = useRef<HTMLInputElement>(null);
  const mainRef = useRef<HTMLDivElement>(null);

  const [query, setQuery] = useState("");
  const [activeCategoryId, setActiveCategoryId] = useState<PublicHelpCategoryId | null>(null);
  const [activeArticleId, setActiveArticleId] = useState<string | null>(null);
  const [openFaqId, setOpenFaqId] = useState<string | null>(PUBLIC_HELP_FAQS[0]?.id ?? null);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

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
        if (mobileMenuOpen) {
          setMobileMenuOpen(false);
        } else if (isSearching && document.activeElement === searchInputRef.current) {
          setQuery("");
        }
      }
    };

    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [isSearching, mobileMenuOpen]);

  const scrollToMain = () => {
    const container = scrollRef.current;
    const target = mainRef.current;
    if (!container || !target) return;
    const top = Math.max(0, target.offsetTop - 72);
    if (typeof container.scrollTo === "function") {
      container.scrollTo({ top, behavior: "smooth" });
    } else {
      container.scrollTop = top;
    }
  };

  const resetHome = () => {
    setQuery("");
    setActiveCategoryId(null);
    setActiveArticleId(null);
    setMobileMenuOpen(false);
  };

  const openCategory = (id: PublicHelpCategoryId) => {
    setQuery("");
    setActiveArticleId(null);
    setActiveCategoryId(id);
    scrollToMain();
  };

  const openArticle = (articleId: string) => {
    const article = getPublicHelpArticle(articleId);
    if (!article) return;
    setQuery("");
    setActiveCategoryId(article.categoryId);
    setActiveArticleId(article.id);
    scrollToMain();
  };

  const applyQuickTag = (tagQuery: string) => {
    setActiveArticleId(null);
    setActiveCategoryId(null);
    setQuery(tagQuery);
    scrollToMain();
  };

  const totalSearchHits = searchResults.articles.length + searchResults.faqs.length;
  const currentYear = new Date().getFullYear();

  return (
    <div ref={scrollRef} className="hc-page">
      <header className="hc-nav">
        <div className="hc-nav-inner">
          <div className="hc-brand-group">
            <Link href="/" aria-label="StruvoCivil home">
              <BrandWordmark
                variant="horizontal"
                size="nav"
                className="w-[162px] sm:w-[192px]"
                animate="enter"
                decorative
              />
            </Link>
            <span className="hc-brand-divider" aria-hidden="true" />
            <button
              type="button"
              className="hc-brand-label border-0 bg-transparent p-0"
              onClick={resetHome}
            >
              Help Center
            </button>
          </div>

          <nav className="hc-nav-actions" aria-label="Help Center navigation">
            <Link href="/" className="hc-nav-link">
              Back to StruvoCivil
              <ArrowUpRight size={14} aria-hidden="true" />
            </Link>
            <Link href="/about" className="hc-nav-link">
              About
            </Link>
            <Link href={loginPath("/dashboard")} className="hc-nav-link">
              Sign in
            </Link>
            <Link href={appEntryPath("/dashboard")} className="hc-btn-primary">
              Launch StruvoCivil
            </Link>
          </nav>

          <button
            type="button"
            className="hc-mobile-toggle"
            aria-label={mobileMenuOpen ? "Close navigation menu" : "Open navigation menu"}
            aria-expanded={mobileMenuOpen}
            onClick={() => setMobileMenuOpen((open) => !open)}
          >
            {mobileMenuOpen ? <X size={18} /> : <Menu size={18} />}
          </button>
        </div>

        <nav
          className="hc-mobile-menu"
          data-open={mobileMenuOpen}
          aria-label="Mobile Help Center navigation"
        >
          <Link href="/" onClick={() => setMobileMenuOpen(false)}>
            Back to StruvoCivil
          </Link>
          <Link href="/about" onClick={() => setMobileMenuOpen(false)}>
            About
          </Link>
          <Link href="/privacy" onClick={() => setMobileMenuOpen(false)}>
            Privacy
          </Link>
          <Link href={loginPath("/dashboard")} onClick={() => setMobileMenuOpen(false)}>
            Sign in
          </Link>
          <Link
            href={appEntryPath("/dashboard")}
            className="hc-btn-primary mt-2"
            onClick={() => setMobileMenuOpen(false)}
          >
            Launch StruvoCivil
          </Link>
        </nav>
      </header>

      <section className="hc-hero" aria-labelledby="hc-hero-heading">
        <svg
          className="hc-hero-contours"
          viewBox="0 0 1440 360"
          preserveAspectRatio="xMidYMid slice"
          aria-hidden="true"
        >
          {CONTOUR_PATHS.map((d, index) => (
            <path
              key={index}
              d={d}
              fill="none"
              stroke="#0f766e"
              strokeWidth="1"
              strokeOpacity={index % 3 === 0 ? "0.14" : "0.08"}
            />
          ))}
        </svg>

        <div className="hc-hero-inner">
          <span className="hc-hero-badge">Open to everyone · No sign-in required</span>
          <h1 id="hc-hero-heading">Hi, how can we help?</h1>
          <p className="hc-hero-sub">
            Plain-English guides, common questions, and export answers for StruvoCivil visitors.
          </p>

          <div className="hc-search-wrap">
            <Search size={19} className="hc-search-icon" aria-hidden="true" />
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
              placeholder="Search guides, formats, sketches, or questions…"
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
                <X size={16} />
              </button>
            )}
          </div>

          <div className="hc-tags-row" aria-label="Popular topics">
            <span className="hc-tags-label">Explore topics:</span>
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
      </section>

      <div ref={mainRef} className="hc-main">
        {isSearching ? (
          <section aria-labelledby="hc-search-heading">
            <div className="hc-view-bar">
              <div className="hc-breadcrumbs" aria-label="Breadcrumb">
                <button type="button" className="hc-breadcrumb-btn" onClick={resetHome}>
                  Help Center
                </button>
                <ChevronRight size={14} aria-hidden="true" />
                <span className="hc-breadcrumb-current">Search results</span>
              </div>
              <button type="button" className="hc-back-btn" onClick={resetHome}>
                <ArrowLeft size={14} aria-hidden="true" />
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
                  : "Browse matching plain-English guides and quick answers below."}
              </p>
            </div>

            {totalSearchHits === 0 ? (
              <div className="hc-empty-state">
                <h3>We couldn’t find an exact match</h3>
                <p>Explore one of the popular topics above or return to all Help Center categories.</p>
                <div className="mt-5 flex flex-wrap justify-center gap-3">
                  <button type="button" className="hc-btn-secondary" onClick={resetHome}>
                    Browse all topics
                  </button>
                  <button
                    type="button"
                    className="hc-btn-primary"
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
                            <ChevronRight size={18} className="hc-article-row-arrow" aria-hidden="true" />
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
                                <Plus size={15} />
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
                <ChevronRight size={14} aria-hidden="true" />
                <button
                  type="button"
                  className="hc-breadcrumb-btn"
                  onClick={() => openCategory(activeCategory.id)}
                >
                  {activeCategory.title}
                </button>
                <ChevronRight size={14} aria-hidden="true" />
                <span className="hc-breadcrumb-current">{activeArticle.title}</span>
              </div>
              <button
                type="button"
                className="hc-back-btn"
                onClick={() => openCategory(activeCategory.id)}
              >
                <ArrowLeft size={14} aria-hidden="true" />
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
                  <ArrowUpRight size={14} aria-hidden="true" />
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
                <ChevronRight size={14} aria-hidden="true" />
                <span className="hc-breadcrumb-current">{activeCategory.title}</span>
              </div>
              <button type="button" className="hc-back-btn" onClick={resetHome}>
                <ArrowLeft size={14} aria-hidden="true" />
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
                    <ChevronRight size={18} className="hc-article-row-arrow" aria-hidden="true" />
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
                        <Icon size={24} strokeWidth={1.9} />
                      </span>
                      <div>
                        <span className="hc-featured-eyebrow">{item.eyebrow}</span>
                        <h2>{item.title}</h2>
                        <p>{item.description}</p>
                        <span className="hc-card-link">
                          {item.cta}
                          <ArrowRight size={14} aria-hidden="true" />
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
                <p>Browse by area — every guide opens right here without signing in.</p>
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
                        <Icon size={21} strokeWidth={1.9} />
                      </span>
                      <h3>{category.title}</h3>
                      <p>{category.description}</p>
                      <span className="hc-cat-count">
                        See all {count} {count === 1 ? "article" : "articles"}
                        <ChevronRight size={14} aria-hidden="true" />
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
                          <Plus size={15} />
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

        <section className="hc-callout" aria-labelledby="hc-callout-heading">
          <div>
            <h2 id="hc-callout-heading">Ready to explore your own site in 3D?</h2>
            <p>
              Launch StruvoCivil when you are ready to model a project, review live quantities, or export CAD and PDF packages.
            </p>
          </div>
          <div className="hc-callout-actions">
            <Link href={appEntryPath("/dashboard")} className="hc-btn-primary">
              Launch StruvoCivil
            </Link>
            <Link href="/" className="hc-btn-secondary">
              Back to website
            </Link>
          </div>
        </section>
      </div>

      <footer className="hc-footer">
        <div className="hc-footer-inner">
          <span>© {currentYear} StruvoCivil</span>
          <nav className="hc-footer-links" aria-label="Footer links">
            <Link href="/">Home</Link>
            <Link href="/about">About</Link>
            <Link href="/privacy">Privacy</Link>
            <Link href={loginPath("/dashboard")}>Sign in</Link>
          </nav>
        </div>
      </footer>
    </div>
  );
}
