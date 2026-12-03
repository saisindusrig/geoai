"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowRight,
  ArrowUpRight,
  Box,
  Building2,
  Droplets,
  Folder,
  GitBranch,
  LayoutGrid,
  List,
  MapPinned,
  MoreHorizontal,
  Route,
  SearchX,
  Search,
  Plus,
  Settings,
  Trash2,
  Waypoints,
  X,
} from "lucide-react";
import { ContentSkeleton, InlineSpinner } from "@/components/ui/loading-feedback";
import { toast } from "@/lib/toast";
import ProjectReturnLink from "./ProjectReturnLink";
import DashboardSidebar from "./DashboardSidebar";
import NewProjectDialog from "./NewProjectDialog";
import "./dashboard-hub.css";
import { api } from "@/lib/api";
import {
  CONSTRUCTION_LABELS,
  type ConstructionType,
} from "@/lib/construction";
import { assetDefinition } from "@/lib/asset-types";
import type { Project, ProjectFolder } from "@/lib/types";
import { LOCAL_SANDBOX_PATH } from "@/lib/local-sandbox";

type FolderFilter = "all" | "unfiled" | number;
type SortOption = "recent" | "name";

function projectLocation(project: Project) {
  if (project.location_name) return project.location_name;
  return project.center_lat != null && project.center_lng != null
    ? `${project.center_lat.toFixed(4)}, ${project.center_lng.toFixed(4)}`
    : "Location not saved";
}

function relativeUpdate(value: string) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "Recently updated";
  return new Intl.RelativeTimeFormat("en", { numeric: "auto" }).format(
    Math.round((date.getTime() - Date.now()) / 86_400_000),
    "day",
  );
}

function typeLabel(type: ConstructionType) {
  return assetDefinition(type)?.name ?? CONSTRUCTION_LABELS[type] ?? type;
}

function TypeIcon({ type }: { type: string }) {
  if (type === "road") return <Route size={17} />;
  if (type === "pipeline") return <GitBranch size={17} />;
  if (type === "dam") return <Droplets size={17} />;
  if (type === "building") return <Building2 size={17} />;
  return <Waypoints size={17} />;
}

const STARTER_STRIP = [
  { label: "Bridge", sub: "Spans & piers", template: "bridge" },
  { label: "Road", sub: "Corridor & grade", template: "road" },
  { label: "Pipeline", sub: "Utility route", template: "pipeline" },
  { label: "Dam", sub: "Impoundment", template: "dam" },
] as const;

export default function CreativeDashboard() {
  const searchRef = useRef<HTMLInputElement>(null);
  const newProjectButton = useRef<HTMLButtonElement>(null);
  const [newProjectOpen, setNewProjectOpen] = useState(false);
  const [newProjectTemplate, setNewProjectTemplate] = useState<string>("unclassified");

  const [collapsed,setCollapsed] = useState(false);
  const [section,setSection] = useState<"overview"|"concepts">("overview");
  const [recentOnly,setRecentOnly] = useState(false);
  const [viewMode, setViewMode] = useState<"grid" | "list">("grid");

  const [projects, setProjects] = useState<Project[] | null>(null);
  const [folders, setFolders] = useState<ProjectFolder[]>([]);
  const [query, setQuery] = useState("");
  const [folderFilter, setFolderFilter] = useState<FolderFilter>("all");
  const [sort, setSort] = useState<SortOption>("recent");
  const [error, setError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const loadingRef = useRef(false);
  const mutations = useRef(new Set<number>());
  const [pendingProjects, setPendingProjects] = useState<Set<number>>(new Set());
  const [activeMenu, setActiveMenu] = useState<number | null>(null);

  const [folderDialog, setFolderDialog] = useState<
    { kind: "create" } | { kind: "rename"; folder: ProjectFolder } | null
  >(null);
  const [folderName, setFolderName] = useState("");
  const [folderError, setFolderError] = useState<string | null>(null);
  const [savingFolder, setSavingFolder] = useState(false);
  const folderSubmitting = useRef(false);
  const folderReturnFocus = useRef<HTMLElement | null>(null);

  const navigate = (target:"overview"|"concepts") => { setSection(target); setActiveMenu(null); if(target === "overview") { setQuery(""); setFolderFilter("all"); setRecentOnly(false); setSort("recent"); } };
  useEffect(() => {
    const key = (event: KeyboardEvent) => {
      if (event.defaultPrevented) return;
      const dialog = (event.target instanceof HTMLElement ? event.target.closest('[role="dialog"]') : null) ?? document.querySelector('[role="dialog"]');
      if (dialog) {
        if (event.key === "Escape" && dialog.getAttribute("aria-labelledby") === "folder-dialog-title" && !folderSubmitting.current) {
          event.preventDefault(); setFolderDialog(null);
        }
        return;
      }
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") { event.preventDefault(); searchRef.current?.focus(); }
      if (event.key === "Escape") { setActiveMenu(null); setFolderDialog(null); }
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, []);
  useEffect(() => {
    if (!folderDialog) return;
    const previous = folderReturnFocus.current;
    const trapFocus = (event: KeyboardEvent) => {
      if (event.key !== "Tab") return;
      const dialog = document.querySelector<HTMLElement>('[role="dialog"]');
      const controls = dialog?.querySelectorAll<HTMLElement>('a[href], button:not([disabled]), input, select');
      if (!controls?.length) return;
      const first = controls[0];
      const last = controls[controls.length - 1];
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
    };
    window.addEventListener("keydown", trapFocus);
    return () => { window.removeEventListener("keydown", trapFocus); previous?.focus(); };
  }, [folderDialog]);

  const load = useCallback(async () => {
    if (loadingRef.current || mutations.current.size) return;
    loadingRef.current = true;
    setRefreshing(true);
    try {
      const [savedProjects, savedFolders] = await Promise.all([
        api.get<Project[]>("/api/projects"),
        api.get<ProjectFolder[]>("/api/project-folders"),
      ]);
      setProjects(savedProjects);
      setFolders(savedFolders);
      setError(null);
    } catch {
      // Preserve previously loaded data during a recoverable refresh failure.
      setError(
        "Saved projects are unavailable. You can retry or create a new project when the backend is available.",
      );
    } finally {
      loadingRef.current = false;
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  // The desktop product bar owns global search; the dashboard owns the result set.
  useEffect(() => {
    const onSearch = (event: Event) => {
      setQuery((event as CustomEvent<string>).detail ?? "");
    };
    window.addEventListener("geoai:project-search", onSearch);
    return () =>
      window.removeEventListener("geoai:project-search", onSearch);
  }, []);

  const constructionProjects = useMemo(
    () =>
      (projects ?? []),
    [projects],
  );

  const visibleProjects = useMemo(() => {
    const search = query.trim().toLowerCase();
    return constructionProjects
      .filter((project) => {
        if (folderFilter === "all") return true;
        if (folderFilter === "unfiled") return project.folder_id == null;
        return project.folder_id === folderFilter;
      })
      .filter((project) =>
        search
          ? `${project.name} ${projectLocation(project)} ${project.project_type}`
              .toLowerCase()
              .includes(search)
          : true,
      )
      .sort((a, b) =>
        sort === "name"
          ? a.name.localeCompare(b.name)
          : new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime(),
      );
  }, [constructionProjects, folderFilter, query, sort]);

  const hasActiveFilter =
    Boolean(query.trim()) || folderFilter !== "all";

  const pending = (id: number, busy: boolean) => {
    if (busy) mutations.current.add(id); else mutations.current.delete(id);
    setPendingProjects(new Set(mutations.current));
  };

  const moveProject = async (project: Project, folderId: number | null) => {
    if (loadingRef.current || mutations.current.has(project.id)) return;
    pending(project.id, true);
    setActiveMenu(null);
    const previousFolder = project.folder_id;
    setProjects(current => current?.map(item => item.id === project.id ? { ...item, folder_id: folderId } : item) ?? current);
    try {
      const updated = await api.put<Project>(`/api/projects/${project.id}`, { folder_id: folderId });
      setProjects(current => current?.map(item => item.id === project.id ? updated : item) ?? current);
      toast("Project folder updated", { variant: "success" });
    } catch {
      setProjects(current => current?.map(item => item.id === project.id ? { ...item, folder_id: previousFolder } : item) ?? current);
      setError("The project folder could not be updated. The previous folder was restored.");
    } finally { pending(project.id, false); }
  };

  const removeProject = async (project: Project) => {
    if (loadingRef.current || mutations.current.has(project.id)) return;
    if (!window.confirm(`Delete “${project.name}”? This cannot be undone.`)) return;
    pending(project.id, true);
    setActiveMenu(null);
    try {
      await api.delete(`/api/projects/${project.id}`);
      setProjects(current => current?.filter(item => item.id !== project.id) ?? current);
      toast("Project deleted", { variant: "success" });
    } catch {
      setError("The project could not be deleted. Please try again.");
    } finally { pending(project.id, false); }
  };

  const openFolderDialog = (folder?: ProjectFolder) => {
    folderReturnFocus.current = document.activeElement as HTMLElement | null;
    setFolderError(null);
    setFolderName(folder?.name ?? "");
    setFolderDialog(folder ? { kind: "rename", folder } : { kind: "create" });
  };

  const saveFolder = async (event: React.FormEvent) => {
    event.preventDefault();
    const trimmedName = folderName.trim();
    if (!folderDialog || !trimmedName || trimmedName.length > 80 || folderSubmitting.current) return;
    folderSubmitting.current = true;
    setFolderError(null);
    setSavingFolder(true);
    try {
      if (folderDialog.kind === "create") {
        const folder = await api.post<ProjectFolder>("/api/project-folders", {
          name: trimmedName,
        });
        setFolders((current) =>
          [...current, folder].sort((a, b) => a.name.localeCompare(b.name)),
        );
      } else {
        const folder = await api.put<ProjectFolder>(
          `/api/project-folders/${folderDialog.folder.id}`,
          { name: trimmedName },
        );
        setFolders((current) =>
          current
            .map((item) => (item.id === folder.id ? folder : item))
            .sort((a, b) => a.name.localeCompare(b.name)),
        );
      }
      setFolderDialog(null);
    } catch {
      setFolderError("That folder name is unavailable. Try another name.");
    } finally {
      folderSubmitting.current = false;
      setSavingFolder(false);
    }
  };

  const deleteFolder = async (folder: ProjectFolder) => {
    if (
      !window.confirm(
        `Delete “${folder.name}”? Its projects will stay available as Unfiled.`,
      )
    )
      return;
    try {
      await api.delete(`/api/project-folders/${folder.id}`);
      setFolders((current) => current.filter((item) => item.id !== folder.id));
      setProjects(
        (current) =>
          current?.map((project) =>
            project.folder_id === folder.id
              ? { ...project, folder_id: null }
              : project,
          ) ?? current,
      );
      if (folderFilter === folder.id) setFolderFilter("all");
    } catch {
      setError("The folder could not be deleted. Please try again.");
    }
  };

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const requested = params.get("newProject");
    if (requested !== "1") return;
    const tpl = params.get("template");
    queueMicrotask(() => {
      if (tpl) setNewProjectTemplate(tpl);
      setNewProjectOpen(true);
    });
    const url = new URL(window.location.href);
    url.searchParams.delete("newProject");
    url.searchParams.delete("template");
    window.history.replaceState(window.history.state, "", url.pathname + url.search + url.hash);
  }, []);
  return (
    <div className={`geo-dashboard-hub ${collapsed?"hub-collapsed":""}`}>
      <DashboardSidebar folders={folders} selected={folderFilter} collapsed={collapsed} onCollapse={()=>setCollapsed(!collapsed)} onFolder={id=>{setFolderFilter(id);setRecentOnly(false);navigate("concepts");}} onManage={openFolderDialog} onNavigate={navigate} section={section}/>
      <div className="hub-main">
        <header className="hub-toolbar"><label className="hub-search"><Search size={16}/><input ref={searchRef} type="search" aria-label="Search projects" placeholder="Search projects..." value={query} onChange={event=>{setQuery(event.target.value); if(event.target.value) navigate("concepts");}}/><kbd>Ctrl K</kbd></label><div className="hub-toolbar-actions"><Link href={LOCAL_SANDBOX_PATH} className="hub-secondary"><Box size={15}/>Open sandbox</Link><button ref={newProjectButton} className="hub-primary" onClick={() => setNewProjectOpen(true)}><Plus size={16}/>New project</button><Link href="/settings" title="Settings" aria-label="Open settings" className="hub-icon-btn"><Settings size={17}/></Link></div></header>
        <div className={`hub-content ${section === "overview" ? "hub-command-center" : "hub-library-view"}`}>
          <ProjectReturnLink projects={projects} />
          <section className="hub-studio-header">
            <div className="hub-studio-title">
              <h1>{section === "overview" ? "Your projects" : "Projects"}</h1>
              <span>Preliminary planning &amp; BOQ estimation</span>
            </div>
            <div className="hub-starter-strip" aria-label="Start from template">
              {STARTER_STRIP.map((item) => (
                <button
                  type="button"
                  key={item.template}
                  onClick={() => {
                    setNewProjectTemplate(item.template);
                    setNewProjectOpen(true);
                  }}
                  className="hub-starter-tile text-left"
                >
                  <div>
                    <strong>{item.label}</strong>
                    <span>{item.sub}</span>
                  </div>
                  <ArrowRight size={14} />
                </button>
              ))}
            </div>
          </section>
          <section id="hub-concepts" className="hub-all-concepts" aria-label="Saved projects"><div className="hub-collection-heading"><h2>{section === "overview" ? "Recent projects" : "Saved projects"}</h2>{section === "overview" && visibleProjects.length > 6 && <button onClick={() => navigate("concepts")}>View all {visibleProjects.length} projects <ArrowRight size={14}/></button>}</div>
          <div className="hub-filters">{(section !== "overview" || visibleProjects.length <= 6) && <span className="hub-collection-count">{projects===null?"—":`${visibleProjects.length} ${visibleProjects.length===1?"project":"projects"}`}</span>}<div className="hub-filter-tabs"><button aria-pressed={folderFilter==="all"&&!recentOnly} onClick={()=>{setFolderFilter("all");setRecentOnly(false);}}>All</button><button aria-pressed={recentOnly} onClick={()=>{setRecentOnly(true);setSort("recent");setFolderFilter("all");}}>Recent</button><button aria-pressed={folderFilter==="unfiled"} onClick={()=>{setFolderFilter("unfiled");setRecentOnly(false);}}>Unfiled</button></div>{typeof folderFilter==="number"&&<button className="hub-folder-chip" onClick={()=>setFolderFilter("all")}>{folders.find(f=>f.id===folderFilter)?.name}<X size={12}/></button>}<div className="hub-filter-right"><div className="hub-view-toggle" role="group" aria-label="Project layout"><button type="button" aria-pressed={viewMode==="grid"} onClick={()=>setViewMode("grid")} title="Grid view" aria-label="Grid view"><LayoutGrid size={15}/></button><button type="button" aria-pressed={viewMode==="list"} onClick={()=>setViewMode("list")} title="List view" aria-label="List view"><List size={15}/></button></div><label className="hub-sort">Sort <select aria-label="Sort projects" value={sort} onChange={e=>setSort(e.target.value as SortOption)}><option value="recent">Recently updated</option><option value="name">Name A–Z</option></select></label></div></div>
          {error && (
            <div role="alert" className="mt-5 flex items-center justify-between gap-3 rounded-xl border border-warning/25 bg-warning/10 px-4 py-3 text-sm text-warning-text">
              <span>{error}</span>
              <button
                type="button"
                onClick={() => void load()}
                disabled={refreshing}
                aria-busy={refreshing}
                className="font-semibold underline underline-offset-2"
              >
                {refreshing && <InlineSpinner />} {refreshing ? "Retrying…" : "Retry"}
              </button>
            </div>
          )}

          {projects === null && !error && <ContentSkeleton label="Loading saved projects…" />}

          {projects !== null && visibleProjects.length === 0 && !error && (
            <div className="mt-5 rounded-2xl border border-dashed border-border bg-card px-7 py-14 text-center">
              {hasActiveFilter ? (
                <SearchX className="mx-auto size-6 text-primary" />
              ) : (
                <Folder className="mx-auto size-6 text-primary" />
              )}
              <h3 className="mt-3 font-semibold text-foreground">
                {hasActiveFilter
                  ? "No matching projects"
                  : "No projects yet"}
              </h3>
              <p className="mx-auto mt-2 max-w-md text-sm leading-6 text-muted-foreground">
                {hasActiveFilter
                  ? "Adjust the search or folder filters to see other saved projects."
                  : "Create a project with a name. Select a site and discuss your ideas inside the workspace."}
              </p>
              {hasActiveFilter ? (
                <button
                  type="button"
                  onClick={() => {
                    setQuery("");
                    setFolderFilter("all");
                  }}
                  className="mt-5 inline-flex rounded-xl border border-border bg-background px-4 py-2.5 text-sm font-semibold text-foreground transition hover:border-primary/45"
                >
                  Clear filters
                </button>
              ) : (
                <button onClick={() => setNewProjectOpen(true)} className="mt-5 inline-flex rounded-xl bg-primary px-4 py-2.5 text-sm font-semibold text-primary-foreground">New Project</button>
              )}
            </div>
          )}

          {visibleProjects.length > 0 && (
            <div className={viewMode === "list" ? "hub-concept-list" : "hub-concept-grid"}>
              {(recentOnly || section === "overview" ? visibleProjects.slice(0,6) : visibleProjects).map((project) => {
                const type = project.project_type as ConstructionType;
                const folder = folders.find(
                  (item) => item.id === project.folder_id,
                );
                return (
                  <article
                    key={project.id}
                    aria-busy={pendingProjects.has(project.id)}
                    className="hub-concept-card group"
                  >
                    <div className="hub-card-top">
                      <span className="hub-card-badge">
                        <span className="hub-card-icon" aria-hidden="true">
                          <TypeIcon type={type} />
                        </span>
                        {typeLabel(type)}
                      </span>
                      <button
                        type="button"
                        onClick={() =>
                          setActiveMenu((current) =>
                            current === project.id ? null : project.id,
                          )
                        }
                        disabled={refreshing || pendingProjects.has(project.id)}
                        aria-label={`Project options for ${project.name}`}
                        title={`Project options for ${project.name}`}
                        aria-expanded={activeMenu === project.id}
                        className="hub-card-menu-btn"
                      >
                        {pendingProjects.has(project.id) ? <InlineSpinner /> : <MoreHorizontal className="size-4" />}
                      </button>
                    </div>
                    <Link
                      href={`/projects/${project.id}/workspace`}
                      className="hub-concept-link"
                    >
                      <h3 className="line-clamp-2 font-semibold leading-snug text-foreground">
                        {project.name}
                      </h3>
                      <p className="mt-1.5 flex items-center gap-1.5 truncate text-xs text-muted-foreground">
                        <MapPinned className="size-3.5 shrink-0 text-[#0f766e]" />
                        {projectLocation(project)}
                      </p>
                      <div className="hub-card-foot">
                        <span className="hub-card-meta">
                          {project.status && (
                            <span className="hub-card-status">
                              <i aria-hidden="true" />
                              {project.status.replaceAll("_", " ")}
                            </span>
                          )}
                          <span>{relativeUpdate(project.updated_at)}</span>
                          {folder?.name && <span>· {folder.name}</span>}
                        </span>
                        <span className="hub-card-open">
                          Open <ArrowUpRight className="size-3.5" />
                        </span>
                      </div>
                    </Link>
                    {activeMenu === project.id && (
                      <div className="absolute top-12 right-4 z-20 w-52 rounded-xl border border-border bg-card p-2 shadow-[var(--shadow-lg)]">
                        <p className="px-2 pb-1 text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
                          Move to folder
                        </p>
                        <button
                          type="button"
                          onClick={() => void moveProject(project, null)}
                          className="flex w-full items-center rounded-lg px-2 py-2 text-left text-xs text-foreground transition hover:bg-surface-hover"
                        >
                          Unfiled
                        </button>
                        {folders.map((item) => (
                          <button
                            key={item.id}
                            type="button"
                            onClick={() => void moveProject(project, item.id)}
                            className="flex w-full items-center rounded-lg px-2 py-2 text-left text-xs text-foreground transition hover:bg-surface-hover"
                          >
                            {item.name}
                          </button>
                        ))}
                        <div className="my-1 border-t border-border" />
                        <button
                          type="button"
                          onClick={() => void removeProject(project)}
                          className="flex w-full items-center gap-2 rounded-lg px-2 py-2 text-left text-xs text-destructive transition hover:bg-destructive/10"
                        >
                          <Trash2 className="size-3.5" />
                          Delete project
                        </button>
                      </div>
                    )}
                  </article>
                );
              })}
            </div>
          )}

          </section>
        </div>
      </div>
      {newProjectOpen && <NewProjectDialog initialTemplate={newProjectTemplate} onClose={() => { setNewProjectOpen(false); setNewProjectTemplate("unclassified"); }} returnFocus={() => newProjectButton.current?.focus()} />}
      {folderDialog && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-8"
          role="dialog"
          aria-modal="true"
          aria-labelledby="folder-dialog-title"
        >
          <form
            onSubmit={saveFolder}
            className="w-[420px] rounded-2xl border border-border bg-card p-6 shadow-[var(--shadow-lg)]"
          >
            <div className="flex items-center justify-between gap-4">
              <div>
                <h2
                  id="folder-dialog-title"
                  className="font-semibold text-foreground"
                >
                  {folderDialog.kind === "create"
                    ? "Create folder"
                    : "Rename folder"}
                </h2>
                <p className="mt-1 text-xs text-muted-foreground">
                  Folders are private to your account.
                </p>
              </div>
              <button
                type="button"
                disabled={savingFolder}
                onClick={() => setFolderDialog(null)}
                aria-label="Close folder dialog"
                className="rounded-lg p-1.5 text-muted-foreground hover:bg-surface-hover hover:text-foreground"
              >
                <X className="size-4" />
              </button>
            </div>
            <label className="mt-5 block text-xs font-semibold text-foreground-secondary">
              Folder name
              <input
                autoFocus
                required
                disabled={savingFolder}
                value={folderName}
                onChange={(event) => setFolderName(event.target.value)}
                maxLength={80}
                className="mt-2 h-10 w-full rounded-xl border border-border bg-background px-3 text-sm text-foreground outline-none focus:border-primary"
              />
            </label>
            {folderError && (
              <p role="alert" className="mt-3 text-xs text-destructive">{folderError}</p>
            )}
            <div className="mt-6 flex items-center justify-between">
              {folderDialog.kind === "rename" ? (
                <button
                  type="button"
                  disabled={savingFolder}
                  onClick={() => void deleteFolder(folderDialog.folder)}
                  className="inline-flex items-center gap-1.5 text-xs font-semibold text-destructive hover:underline"
                >
                  <Trash2 className="size-3.5" />
                  Delete folder
                </button>
              ) : (
                <span />
              )}
              <button
                disabled={savingFolder || !folderName.trim()}
                className="rounded-xl bg-primary px-4 py-2.5 text-sm font-semibold text-primary-foreground disabled:cursor-not-allowed disabled:opacity-50"
              >
                {savingFolder && <InlineSpinner />}
                {savingFolder
                  ? "Saving…"
                  : folderDialog.kind === "create"
                    ? "Create folder"
                    : "Save name"}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
