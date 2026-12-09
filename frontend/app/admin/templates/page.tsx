"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft, Building2, Check, Code2, Copy, Droplets, GitBranch, Layers, Pencil, Plus, Route, Search, Waypoints, X } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ContentSkeleton } from "@/components/ui/loading-feedback";
import { api } from "@/lib/api";
import { toast, toastPromise } from "@/lib/toast";
import type { Project, ProjectTemplate } from "@/lib/types";
import { useAuthUser } from "@/lib/useAuthUser";

function formatKey(key: string): string {
  return key
    .replace(/_sqm$/i, " (m²)")
    .replace(/_mm$/i, " (mm)")
    .replace(/_m$/i, " (m)")
    .replace(/_/g, " ")
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

function TypeIcon({ type }: { type: string }) {
  if (type === "building") return <Building2 className="size-4" />;
  if (type === "road") return <Route className="size-4" />;
  if (type === "pipeline") return <GitBranch className="size-4" />;
  if (type === "dam") return <Droplets className="size-4" />;
  if (type === "flyover" || type === "bridge") return <Waypoints className="size-4" />;
  return <Layers className="size-4" />;
}

export default function TemplatesPage() {
  const router = useRouter();
  const { isAdmin, loading: authLoading } = useAuthUser();
  const loadPending = useRef(false);
  const [loading, setLoading] = useState(true);
  const [templates, setTemplates] = useState<ProjectTemplate[]>([]);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [draftJson, setDraftJson] = useState("");
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [typeFilter, setTypeFilter] = useState<string>("all");
  const [copiedId, setCopiedId] = useState<number | null>(null);
  const [creatingId, setCreatingId] = useState<number | null>(null);

  const load = useCallback(async () => {
    if (loadPending.current) return;
    loadPending.current = true;
    setLoading(true);
    try {
      const list = await api.get<ProjectTemplate[]>("/api/admin/templates");
      setTemplates(list);
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load templates.");
    } finally {
      loadPending.current = false;
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  const types = useMemo(
    () => ["all", ...Array.from(new Set(templates.map((t) => t.project_type)))],
    [templates],
  );

  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    return templates.filter((t) => {
      if (typeFilter !== "all" && t.project_type !== typeFilter) return false;
      if (!q) return true;
      return (
        t.name.toLowerCase().includes(q) ||
        t.project_type.toLowerCase().includes(q) ||
        JSON.stringify(t.default_parameters_json).toLowerCase().includes(q)
      );
    });
  }, [templates, query, typeFilter]);

  const startEdit = (t: ProjectTemplate) => {
    setEditingId(t.id);
    setDraftJson(JSON.stringify(t.default_parameters_json, null, 2));
    setError("");
  };

  const save = async (t: ProjectTemplate) => {
    try {
      const parsed = JSON.parse(draftJson);
      await toastPromise(
        api.put(`/api/admin/templates/${t.id}`, {
          project_type: t.project_type,
          name: t.name,
          default_parameters_json: parsed,
        }),
        { loading: "Saving template…", success: "Template saved" },
      );
      setEditingId(null);
      void load();
    } catch (e) {
      setError(e instanceof SyntaxError ? "Invalid JSON" : String(e));
    }
  };

  const copyJson = async (t: ProjectTemplate) => {
    try {
      await navigator.clipboard.writeText(JSON.stringify(t.default_parameters_json, null, 2));
      setCopiedId(t.id);
      toast("Template parameters copied", { variant: "success" });
      window.setTimeout(() => setCopiedId((c) => (c === t.id ? null : c)), 1800);
    } catch {
      toast("Could not copy to clipboard");
    }
  };

  const createFromTemplate = async (t: ProjectTemplate) => {
    if (creatingId !== null) return;
    setCreatingId(t.id);
    try {
      const project = await api.post<Project>("/api/projects", {
        name: t.name,
        project_type: t.project_type,
      });
      if (Number.isSafeInteger(project.id) && project.id > 0) {
        router.push(`/projects/${project.id}/workspace`);
      }
    } catch (err) {
      toast(err instanceof Error ? err.message : "Could not create project", { variant: "error" });
    } finally {
      setCreatingId(null);
    }
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-hidden bg-[#f8fafc] text-foreground">
      <header className="flex shrink-0 flex-wrap items-center justify-between gap-4 border-b border-border bg-white px-6 py-3.5 lg:px-10">
        <div className="flex items-center gap-3">
          <Link
            href="/settings"
            className="inline-flex items-center gap-1.5 rounded-xl border border-border bg-white px-3 py-1.5 text-xs font-semibold text-foreground-secondary transition hover:border-[#cbd5e1] hover:text-foreground"
          >
            <ArrowLeft className="size-3.5" />
            Settings
          </Link>
          <span className="text-xs text-muted-foreground">/</span>
          <h1 className="text-base font-semibold tracking-tight text-foreground">Project Templates</h1>
          {!authLoading && !isAdmin && <Badge variant="outline">Read-only</Badge>}
        </div>

        <label className="flex h-9 w-full items-center gap-2 rounded-xl border border-border bg-[#f8fafc] px-3 text-xs text-muted-foreground focus-within:border-primary focus-within:bg-white sm:w-72">
          <Search className="size-3.5 shrink-0" />
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search templates or parameters…"
            aria-label="Search templates"
            className="w-full bg-transparent text-foreground outline-none"
          />
        </label>
      </header>

      <div className="min-h-0 flex-1 overflow-y-auto px-6 py-6 pb-20 lg:px-10">
        {!loading && templates.length > 0 && (
          <div className="mb-6 flex flex-wrap items-center gap-2">
            {types.map((type) => {
              const active = typeFilter === type;
              return (
                <button
                  key={type}
                  type="button"
                  onClick={() => setTypeFilter(type)}
                  className={`rounded-xl border px-3 py-1.5 text-xs font-semibold capitalize transition ${
                    active
                      ? "border-primary bg-primary/10 text-primary"
                      : "border-border bg-white text-foreground-secondary hover:border-[#cbd5e1] hover:text-foreground"
                  }`}
                >
                  {type.replace(/_/g, " ")}
                </button>
              );
            })}
          </div>
        )}

        {loading && <ContentSkeleton label="Loading templates…" layout="rows" />}
        {!loading && !error && visible.length === 0 && (
          <p role="status" className="rounded-2xl border border-dashed border-border bg-white p-10 text-center text-sm text-muted-foreground">
            {templates.length === 0 ? "No templates recorded yet." : "No templates match your filter."}
          </p>
        )}
        {error && (
          <div className="mb-4 flex items-center gap-3">
            <Button variant="outline" size="sm" disabled={loading} onClick={() => void load()}>
              Retry templates
            </Button>
            <p role="alert" className="text-sm text-destructive">{error}</p>
          </div>
        )}

        <div className="grid gap-5 md:grid-cols-2 2xl:grid-cols-3">
          {visible.map((t) => {
            const params = Object.entries(t.default_parameters_json ?? {});
            const editing = editingId === t.id;
            return (
              <Card key={t.id} className="flex flex-col justify-between rounded-2xl border-border bg-white shadow-xs">
                <CardHeader className="flex-row items-start justify-between gap-3 space-y-0 border-b border-border pb-4">
                  <div className="flex items-start gap-3">
                    <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-primary/10 text-primary">
                      <TypeIcon type={t.project_type} />
                    </div>
                    <div>
                      <Badge variant="accent" className="mb-1 capitalize">
                        {t.project_type.replace(/_/g, " ")}
                      </Badge>
                      <CardTitle className="text-sm leading-snug">{t.name}</CardTitle>
                    </div>
                  </div>

                  <div className="flex items-center gap-1">
                    <button
                      type="button"
                      onClick={() => void copyJson(t)}
                      title="Copy JSON"
                      aria-label={`Copy JSON for ${t.name}`}
                      className="grid size-8 place-items-center rounded-lg text-muted-foreground transition hover:bg-muted hover:text-foreground"
                    >
                      {copiedId === t.id ? <Check className="size-3.5 text-primary" /> : <Copy className="size-3.5" />}
                    </button>
                    {isAdmin && !editing && (
                      <button
                        type="button"
                        onClick={() => startEdit(t)}
                        title="Edit JSON"
                        aria-label={`Edit ${t.name}`}
                        className="grid size-8 place-items-center rounded-lg text-muted-foreground transition hover:bg-muted hover:text-foreground"
                      >
                        <Pencil className="size-3.5" />
                      </button>
                    )}
                  </div>
                </CardHeader>

                <CardContent className="flex flex-1 flex-col justify-between gap-4 pt-4">
                  {editing ? (
                    <div className="space-y-3">
                      <div className="flex items-center justify-between text-xs text-muted-foreground">
                        <span className="inline-flex items-center gap-1.5 font-medium">
                          <Code2 className="size-3.5" /> Parameters JSON
                        </span>
                        <button
                          type="button"
                          onClick={() => setEditingId(null)}
                          className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground"
                        >
                          <X className="size-3.5" /> Cancel
                        </button>
                      </div>
                      <textarea
                        aria-label="Template JSON"
                        placeholder="Template JSON"
                        value={draftJson}
                        onChange={(e) => setDraftJson(e.target.value)}
                        rows={10}
                        className="w-full rounded-xl border border-border bg-[#f8fafc] p-3 font-mono text-xs focus:border-primary focus:bg-white focus:outline-none"
                      />
                      <div className="flex justify-end gap-2">
                        <Button type="button" variant="outline" size="sm" onClick={() => setEditingId(null)}>
                          Cancel
                        </Button>
                        <Button type="button" size="sm" onClick={() => void save(t)}>
                          Save template
                        </Button>
                      </div>
                    </div>
                  ) : (
                    <>
                      <div className="grid grid-cols-2 gap-2">
                        {params.map(([key, val]) => (
                          <div key={key} className="rounded-xl border border-border bg-[#f8fafc] px-3 py-2">
                            <p className="truncate text-[11px] text-muted-foreground">{formatKey(key)}</p>
                            <p className="mt-0.5 truncate font-mono text-xs font-semibold text-foreground">
                              {String(val)}
                            </p>
                          </div>
                        ))}
                      </div>

                      <div className="flex items-center justify-between border-t border-border pt-3">
                        <span className="text-[11px] text-muted-foreground">
                          {params.length} default {params.length === 1 ? "parameter" : "parameters"}
                        </span>
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          disabled={creatingId === t.id}
                          onClick={() => void createFromTemplate(t)}
                          className="h-8 rounded-xl px-3 text-xs font-semibold"
                        >
                          <Plus className="mr-1 size-3.5" />
                          {creatingId === t.id ? "Creating…" : "Use template"}
                        </Button>
                      </div>
                    </>
                  )}
                </CardContent>
              </Card>
            );
          })}
        </div>
      </div>
    </div>
  );
}
